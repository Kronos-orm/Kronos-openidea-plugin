"""Coordinate an explicitly selected Kotlin LSP with the Kronos FIR snapshots."""
import json
import os
from pathlib import Path
import subprocess
import threading

from lsp_features import SELECTOR, locate


def resolved_literal(document, snapshot, diagnostic):
    """JetBrains may infer listOf<T> from [row.uid] before a projection exists.

    Require the compiler's actual receiver and a matching property in this exact
    bracket expression. Unrelated inference errors and unrecognised forms stay.
    """
    if ("listOf" not in diagnostic.get("message", "") or not snapshot
            or any(row["severity"] == 1 for row in snapshot["diagnostics"])):
        return False
    span = diagnostic["range"]
    left = document.caret(span["start"])
    right = document.caret(span["end"])
    literal = document.text[left:right]
    if not (literal.startswith("[") and literal.endswith("]")):
        return False
    for receiver in snapshot["receivers"]:
        start = document.index(receiver["start"])
        end = document.index(receiver["end"])
        if left < start < end < right:
            selector = SELECTOR.match(document.text, end, right)
            if selector and any(m["name"] == selector["name"].strip("`") for m in receiver["members"]):
                return True
    return False


def confirmed_member(document, snapshot, diagnostic):
    """Only replace a Kotlin unknown-member report on the exact FIR-resolved selector.

    A misspelled member, an error in the receiver or an unrelated Kotlin error
    must survive. Ranges from another document revision are never compared.
    """
    if not snapshot:
        return False
    try:
        if diagnostic.get("code") == "CANNOT_INFER_PARAMETER_TYPE":
            return resolved_literal(document, snapshot, diagnostic)
        if diagnostic.get("code") != "UNRESOLVED_REFERENCE":
            return False
        span = diagnostic["range"]
        offset = document.caret(span["start"])
        match = locate(document, snapshot, offset, False)
        if not match or not match[1]:
            return False
        _, member, left, right = match
        return (member["name"] == document.text[left:right].strip("`")
                and span == document.span(document.units(left), document.units(right)))
    except (KeyError, ValueError, TypeError, IndexError):
        return False


class KotlinSession:
    """Pass ordinary editing to JetBrains. Resolve projections before asking Kotlin.

    JetBrains keeps its own classloader, Gradle model and Kotlin version. Only
    the native server sees client responses to server-initiated requests.
    """

    def __init__(self, server, receive, send):
        self.server = server
        self.receive = receive
        self.send = send
        self.child = None
        self.initializing = None
        self.requests = {}
        self.kotlin = {}
        self.fir = {}
        self.pulls = {}
        self.actions = {}

    def start(self, message):
        root = self.server.views.root
        program = Path(os.environ["KRONOS_KOTLIN_LSP"])
        if (not program.is_absolute() or not program.is_file() or program.resolve().is_relative_to(root)
                or not os.access(program, os.X_OK)):
            raise ValueError("Expected a trusted Kotlin LSP outside the project")
        env = {k: v for k, v in os.environ.items() if not k.startswith("KRONOS_")}
        self.child = subprocess.Popen([str(program), "--stdio"], stdin=subprocess.PIPE,
                                      stdout=subprocess.PIPE, cwd=root, env=env)
        self.initializing = message["id"]
        threading.Thread(target=self.read, daemon=True).start()
        self.write(message)

    def write(self, message):
        """Forward the unchanged JSON-RPC id, including references from cancel notifications."""
        raw = json.dumps(message, separators=(",", ":")).encode()
        self.child.stdin.write(f"Content-Length: {len(raw)}\r\n\r\n".encode() + raw)
        self.child.stdin.flush()

    def read(self):
        """Serialize native replies with document updates before consulting FIR state."""
        try:
            while (frame := self.receive(self.child.stdout)) is not None:
                with self.server.lock:
                    self.handle(json.loads(frame))
        finally:
            with self.server.lock:
                if not self.server.stopped:
                    self.send(method="window/logMessage", params={"type": 1, "message": "Kotlin LSP stopped"})

    def handle(self, message):
        key = message.get("id")
        method = message.get("method")
        if self.initializing is not None and key == self.initializing and not method:
            self.initializing = None
            if "result" in message:
                caps = message["result"]["capabilities"]
                caps["hoverProvider"] = caps["definitionProvider"] = caps["typeDefinitionProvider"] = True
                caps.setdefault("completionProvider", {"triggerCharacters": ["."]})
                message["result"]["serverInfo"] = {"name": "Kronos + Kotlin", "version": "0.5.0"}
        elif method == "textDocument/publishDiagnostics":
            params = message["params"]
            uri = params["uri"]
            doc = self.server.documents.get(uri)
            if doc is not None:
                if params.get("version") not in (None, doc.version):
                    return
                self.kotlin[uri] = (doc.version, params["diagnostics"])
                if uri in self.server.results:
                    self.publish(uri)
                else:
                    self.server.submit(self.server.job(uri, None))
                return
        elif not method and key in self.actions:
            uri, doc, fixes = self.actions.pop(key)
            if self.server.documents.get(uri) is doc and "result" in message:
                native = message["result"] or []
                message["result"] = native + [fix for fix in fixes if not any(
                    action.get("title") == fix["title"] for action in native)]
        elif not method and key in self.pulls:
            uri, version = self.pulls.pop(key)
            item = message.get("result") or {}
            doc = self.server.documents.get(uri)
            if doc is None or doc.version != version:
                self.send(id=key, error={"code": -32801, "message": "Document changed"})
                return
            if item.get("kind") == "full":
                if uri in self.server.results:
                    self.finish_pull(uri, message)
                else:
                    # OpenIDEA can retain a native pull after a later diagnostic push.
                    # Wait on the same revision as hover without blocking the reader.
                    job = self.server.job(uri, None)
                    job.pulls[key] = message
                    self.server.submit(job)
                return
        self.send(**message)

    def finish_pull(self, uri, message):
        """Only publish a complete report after both providers have answered."""
        item = message["result"]
        item["items"] = self.merge(uri, item["items"])
        item.pop("resultId", None)
        self.send(**message)

    def merge(self, uri, items):
        doc = self.server.documents[uri]
        snapshot = self.server.results.get(uri)
        rows = [d for d in items if not confirmed_member(doc, snapshot, d)]
        if not snapshot:
            return rows
        for row in self.fir.get(uri, []):
            if not any(d.get("code") == row["code"] and d.get("range", {}).get("start") == row["range"]["start"]
                       for d in rows):
                rows.append(row)
        return rows

    def publish(self, uri):
        doc = self.server.documents[uri]
        version, rows = self.kotlin.get(uri, (None, []))
        self.server.publish_rows(uri, self.merge(uri, rows if version == doc.version else []))

    def close(self):
        if not self.child:
            return
        self.child.stdin.close()
        try:
            self.child.wait(timeout=3)
        except subprocess.TimeoutExpired:
            self.child.terminate()
            try:
                self.child.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.child.kill()
                self.child.wait()
