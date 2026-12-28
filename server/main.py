#!/usr/bin/env python3
"""Kronos LSP server. All stdout bytes belong to the JSON-RPC transport."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import sys
import threading

from analysis import analyze, _module
from compiler_worker import worker
from opt_in import actions
from lsp_documents import Document, local_path, number, project_file
from lsp_features import Views, diagnostics, locate, respond


FEATURES = {"textDocument/completion", "textDocument/hover", "textDocument/definition", "textDocument/typeDefinition"}
CAPABILITIES = {
    "positionEncoding": "utf-16",
    "textDocumentSync": {"openClose": True, "change": 2},
    "completionProvider": {"triggerCharacters": ["."]},
    "hoverProvider": True,
    "codeActionProvider": {"codeActionKinds": ["quickfix"]},
    "definitionProvider": True,
    "typeDefinitionProvider": True,
}


def receive(stream):
    """Read one frame. A broken length cannot be recovered by scanning JSON for newlines."""
    length = None
    for _ in range(32):
        line = stream.readline(8192)
        if not line:
            return None
        if line in (b"\r\n", b"\n"):
            if length is None or not 0 < length <= 32 * 1024 * 1024:
                raise ValueError("invalid Content-Length")
            data = stream.read(length)
            if len(data) != length:
                raise EOFError()
            return data
        name, value = line.split(b":", 1)
        if name.lower() == b"content-length":
            if length is not None:
                raise ValueError("duplicate Content-Length")
            length = int(value)
    raise ValueError("too many headers")


def send(**message):
    data = json.dumps({"jsonrpc": "2.0", **message}, ensure_ascii=True, separators=(",", ":")).encode()
    sys.stdout.buffer.write(f"Content-Length: {len(data)}\r\n\r\n".encode() + data)
    sys.stdout.buffer.flush()


def error(request, code, message):
    send(id=request, error={"code": code, "message": message})


def authorized_root(params):
    """Only the launcher can grant filesystem access. A client cannot widen that grant."""
    raw = os.environ.get("KRONOS_PROJECT_ROOT")
    if not raw or not Path(raw).is_absolute():
        raise ValueError("Set KRONOS_PROJECT_ROOT to an absolute project directory")
    root = Path(raw).resolve(strict=True)
    if not root.is_dir() or root == root.parent:
        raise ValueError("Invalid KRONOS_PROJECT_ROOT")
    folders = params.get("workspaceFolders") or []
    roots = [local_path(item["uri"]) for item in folders]
    if not roots and params.get("rootUri"):
        roots = [local_path(params["rootUri"])]
    if roots and root not in roots:
        raise ValueError("Workspace does not match KRONOS_PROJECT_ROOT")
    return root


@dataclass
class Job:
    uri: str
    caret: int | None
    cancel: threading.Event = field(default_factory=threading.Event)
    requests: dict = field(default_factory=dict)
    pulls: dict = field(default_factory=dict)
    submitted: bool = False


class Server:
    """Serialize protocol state while the compiler runs outside the lock on one worker."""

    def __init__(self):
        self.lock = threading.RLock()
        self.kotlin = None
        if os.environ.get("KRONOS_KOTLIN_LSP"):
            from kotlin_session import KotlinSession
            self.kotlin = KotlinSession(self, receive, send)
        self.compiler = ThreadPoolExecutor(max_workers=1)
        self.views = None
        self.stopped = False
        self.documents = {}
        self.previews = {}
        self.jobs = {}
        self.results = {}
        self.published = {}
        self.timer = None

    def affected(self, changed, uri):
        """Only source files in the same compiler module can affect a local overlay."""
        if changed is None or changed == uri:
            return True
        a, b = (project_file(self.views.root, key) for key in (changed, uri))
        return not a or not b or _module(self.views.root, a) == _module(self.views.root, b)

    def forget(self, request):
        if self.kotlin:
            self.kotlin.requests.pop(request, None)

    def invalidate(self, preview=None, preserve_links=False, changed=None):
        """An open sibling can affect inferred types. Retire every old snapshot atomically."""
        if self.timer:
            self.timer.cancel()
            self.timer = None
        for key, job in list(self.jobs.items()):
            if (preview is not None and job.uri != preview) or not self.affected(changed, job.uri):
                continue
            del self.jobs[key]
            job.cancel.set()
            for request in (*job.requests, *job.pulls):
                self.forget(request)
                error(request, -32801, "Document changed")
        if preview is not None:
            self.results.pop(preview, None)
            self.previews[preview].clear()
            return
        for uri in list(self.results):
            if self.affected(changed, uri):
                self.results.pop(uri)
        for uri, views in self.previews.items():
            if self.affected(changed, uri):
                views.clear()
        if self.views:
            self.views.clear(preserve_links)

    def refresh(self, preview=None, preserve_links=False, changed=None):
        self.invalidate(preview, preserve_links, changed)
        if self.documents:
            # A burst of edits or of opened buffers only schedules the last complete snapshot.
            self.timer = threading.Timer(0.25, self.publish_pending)
            self.timer.daemon = True
            self.timer.start()

    def publish_pending(self):
        with self.lock:
            if self.timer is not threading.current_thread():
                return
            for uri in reversed(self.documents):
                if uri not in self.results:
                    self.submit(self.job(uri, None))

    def job(self, uri, caret):
        key = (uri, caret)
        if key not in self.jobs:
            self.jobs[key] = Job(uri, caret)
        return self.jobs[key]

    def submit(self, job):
        if not job.submitted:
            job.submitted = True
            self.compiler.submit(self.compute, job)

    def compute(self, job):
        """A cancelled or superseded invocation must never publish or satisfy a reused request ID."""
        with self.lock:
            if job.cancel.is_set():
                return
            root = self.views.root
            # A transient preview sees real unsaved buffers, but never another
            # preview. Physical editors must never inherit preview declarations.
            snapshot = {uri: doc.text for uri, doc in self.documents.items()
                        if uri not in self.previews or uri == job.uri}
        try:
            result = analyze(root, snapshot, job.uri, job.caret, cancel=job.cancel)
            with self.lock:
                if job.cancel.is_set():
                    return
                if job.caret is None:
                    self.results[job.uri] = result
                    self.publish(job.uri, diagnostics(self.documents[job.uri], result))
                for reply in job.pulls.values():
                    self.kotlin.finish_pull(job.uri, reply)
                for request, (method, caret) in job.requests.items():
                    self.answer(request, method, job.uri, caret, result)
                self.jobs.pop((job.uri, job.caret), None)
        except Exception as exc:
            with self.lock:
                if job.cancel.is_set():
                    return
                self.jobs.pop((job.uri, job.caret), None)
                # Kotlin remains authoritative if the projection could not be analysed.
                if self.kotlin and job.caret is None:
                    self.results.pop(job.uri, None)
                    for reply in job.pulls.values():
                        self.kotlin.send(**reply)
                    if job.uri in self.kotlin.kotlin:
                        self.kotlin.publish(job.uri)
                # Do not turn compiler failure into an empty successful diagnostic report.
                reason = f"Kronos analysis failed ({type(exc).__name__}). Check the compiler setup."
                for request in job.requests:
                    self.forget(request)
                    error(request, -32603, reason)
                send(method="window/logMessage", params={"type": 1, "message": reason})

    def answer(self, request, method, uri, caret, result):
        try:
            views = self.previews.get(uri, self.views)
            value = respond(method, result, self.documents[uri], caret, views, self.documents)
            self.reply(request, method, uri, caret, value)
        except (ValueError, KeyError, TypeError, OSError):
            self.forget(request)
            error(request, -32603, "Invalid compiler location or unavailable navigation target")

    def reply(self, request, method, uri, caret, value):
        if self.kotlin and not (value and (method != "textDocument/completion" or value["items"])):
            message = self.kotlin.requests.pop(request, None)
            if message:
                self.kotlin.write(message)
                return
        self.forget(request)
        send(id=request, result=value)

    def publish(self, uri, entries):
        if self.kotlin:
            if uri in self.results:
                self.kotlin.fir[uri] = entries
                self.kotlin.publish(uri)
            else:
                self.publish_rows(uri, entries)
        else:
            self.publish_rows(uri, entries)

    def publish_rows(self, uri, entries):
        payload = {"uri": uri, "version": self.documents[uri].version, "diagnostics": entries}
        if self.published.get(uri) != payload:
            send(method="textDocument/publishDiagnostics", params=payload)
            self.published[uri] = payload

    def cancel(self, request):
        for key, job in self.jobs.items():
            if request in job.pulls:
                del job.pulls[request]
                error(request, -32800, "Request cancelled")
                return
            if request in job.requests:
                del job.requests[request]
                error(request, -32800, "Request cancelled")
                # A hover may share an ongoing diagnostics pass with other requests.
                if not job.requests and job.caret is not None:
                    job.cancel.set()
                    del self.jobs[key]
                return

    def document_event(self, method, params, request):
        item = params["textDocument"]
        uri = item["uri"]
        doc = self.documents.get(uri)
        if method == "textDocument/didClose":
            if doc:
                self.publish_rows(uri, [])
                self.published.pop(uri, None)
                del self.documents[uri]
                self.refresh(uri if uri in self.previews else None, changed=uri)
                self.previews.pop(uri, None)
            return
        path = project_file(self.views.root, uri)
        if path is None:
            if request is not None:
                send(id=request, result=None)
            return
        if method in ("textDocument/didOpen", "textDocument/didChange"):
            version = number(item["version"])
            if doc and version <= doc.version:
                return
            if method == "textDocument/didOpen":
                # Explicit opt-in only. Ordinary new files also lack a path
                # on disk, but still participate in shared source resolution.
                opened = Document(item["text"], version)
                if params.get("kronosPreview") is True:
                    if doc or path.exists() or len(self.previews) >= 8:
                        raise ValueError("Expected a new, unsaved preview")
                    self.previews[uri] = Views(self.views.root)
                elif uri in self.previews:
                    raise ValueError("Close the preview before opening a source file")
                self.documents[uri] = opened
            elif doc:
                self.documents[uri] = doc.change(version, params["contentChanges"])
            else:
                return
            self.refresh(uri if uri in self.previews else None, changed=uri)
        elif method in FEATURES and request is not None:
            if not doc:
                send(id=request, result=None)
                return
            caret = doc.caret(params["position"])
            completion = method == "textDocument/completion"
            existing = self.results.get(uri)
            if existing is not None and (not completion or locate(doc, existing, caret, True)):
                self.answer(request, method, uri, caret, existing)
                return
            job = self.job(uri, caret if completion else None)
            job.requests[request] = (method, caret)
            self.submit(job)

    def dispatch(self, message):
        """Process one message under the session lock, including all outgoing notifications."""
        method = message["method"]
        params = message.get("params") or {}
        request = message.get("id")
        if self.kotlin and self.views is not None and not self.stopped:
            if self.route_kotlin(message, params, method, request):
                return
        if self.stopped:
            if request is not None:
                error(request, -32600, "Server shut down")
        elif method == "initialize" and self.views is None:
            self.views = Views(authorized_root(params))
            if self.kotlin:
                self.kotlin.start(message)
            else:
                send(id=request, result={"capabilities": CAPABILITIES, "serverInfo": {"name": "Kronos"}})
        elif self.views is None:
            if request is not None:
                error(request, -32002, "Server not initialized")
        elif method == "textDocument/codeAction":
            uri = params["textDocument"]["uri"]
            doc = self.documents.get(uri)
            send(id=request, result=actions(uri, doc, self.results.get(uri), params) if doc else [])
        elif method == "shutdown":
            self.stopped = True
            self.invalidate()
            send(id=request, result=None)
        elif method == "$/cancelRequest":
            self.cancel(params["id"])
        elif method in FEATURES or method in {"textDocument/didOpen", "textDocument/didChange", "textDocument/didClose"}:
            self.document_event(method, params, request)
        elif method == "workspace/didChangeWatchedFiles":
            if any(project_file(self.views.root, item["uri"]) for item in params["changes"]):
                self.refresh(preserve_links=True)
        elif method == "workspace/didChangeConfiguration":
            self.refresh(preserve_links=True)
        elif request is not None:
            error(request, -32601, "Unknown method")

    def route_kotlin(self, message, params, method, request):
        """Intercept projection requests only within the configured source root."""
        uri = (params or {}).get("textDocument", {}).get("uri")
        doc = self.documents.get(uri)
        if method in FEATURES and doc is not None:
            self.kotlin.requests[request] = message
            return False
        if method == "textDocument/codeAction" and doc:
            fixes = actions(uri, doc, self.results.get(uri), params)
            if fixes:
                self.kotlin.actions[request] = (uri, doc, fixes)
        if method == "textDocument/diagnostic" and doc:
            # A server-side unchanged result cannot include freshly computed FIR findings.
            params.pop("previousResultId", None)
            self.kotlin.pulls[request] = (uri, doc.version)
        if method == "$/cancelRequest":
            self.forget(params["id"])
            self.kotlin.actions.pop(params["id"], None)
            if any(params["id"] in job.pulls for job in self.jobs.values()):
                self.cancel(params["id"])
                return True
        if method == "textDocument/didClose":
            self.kotlin.kotlin.pop(uri, None)
            self.kotlin.fir.pop(uri, None)
        if method == "shutdown":
            self.stopped = True
            self.invalidate()
        self.kotlin.write(message)
        return method not in {"textDocument/didOpen", "textDocument/didChange", "textDocument/didClose",
                              "workspace/didChangeWatchedFiles", "workspace/didChangeConfiguration",
                              "$/cancelRequest"}

    def forward_response(self, message):
        if not self.kotlin or not self.kotlin.child:
            return False
        self.kotlin.write(message)
        return True

    def run(self):
        try:
            while (frame := receive(sys.stdin.buffer)) is not None:
                with self.lock:
                    try:
                        message = json.loads(frame.decode("utf-8"))
                    except ValueError:
                        error(None, -32700, "Invalid JSON")
                        continue
                    if isinstance(message, dict) and "method" not in message and self.forward_response(message):
                        continue
                    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0" or not isinstance(message.get("method"), str):
                        error(None, -32600, "Invalid request")
                        continue
                    if message["method"] == "exit":
                        if self.kotlin and self.kotlin.child:
                            self.kotlin.write(message)
                        break
                    try:
                        self.dispatch(message)
                    except (ValueError, OSError, KeyError, TypeError, RuntimeError):
                        if "id" in message:
                            error(message["id"], -32602, "Invalid request parameters or unauthorized workspace")
                        else:
                            send(method="window/logMessage", params={"type": 1, "message": "Invalid document update"})
        finally:
            with self.lock:
                self.invalidate()
            self.compiler.shutdown(wait=True, cancel_futures=True)
            # Windows locks the JVM working directory until the child actually exits.
            # Shut it down before Python finalizes TemporaryDirectory objects.
            try:
                worker.close()
            finally:
                if self.kotlin:
                    self.kotlin.close()
        return 0 if self.stopped else 1


def configure_launcher():
    """Use a complete explicit session or the installation's single module, never mix them."""
    required = {"KRONOS_PROJECT_ROOT", "KRONOS_COMPILER_CP", "KRONOS_PROJECT_CP",
                "KRONOS_PLUGIN_JAR", "KRONOS_OBSERVER_JAR"}
    if required.intersection(os.environ):
        if not all(os.environ.get(key) for key in required):
            raise SystemExit("Incomplete Kronos environment. Load all settings or clear them.")
        return
    config = Path(__file__).resolve().parents[1] / "launcher.json"
    if config.is_symlink() or not config.is_file():
        raise SystemExit("Run setup.py for a trusted module before starting Kronos.")
    settings = json.loads(config.read_text(encoding="utf-8"))
    if not isinstance(settings, dict) or settings.keys() != required | {"JAVA_HOME"} or not all(
            isinstance(value, str) and value for value in settings.values()):
        raise SystemExit("Invalid launcher.json. Run setup.py again.")
    os.environ.update(settings)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stdio", action="store_true", required=True)
    parser.parse_args()
    configure_launcher()
    sys.exit(Server().run())
