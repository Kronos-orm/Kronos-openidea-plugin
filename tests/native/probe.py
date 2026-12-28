"""Exercise the unmodified Kotlin language server over stdio in a disposable Gradle project."""
import argparse
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time


class Client:
    def __init__(self, executable, project):
        self.root = project.resolve()
        self.responses = queue.Queue()
        self.sequence = 0
        self.published = {}
        env = {k: v for k, v in os.environ.items() if not k.startswith('KRONOS_')}
        self.server = subprocess.Popen([executable.resolve(), '--stdio'], cwd=self.root, env=env,
                                       stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=sys.stderr)
        threading.Thread(target=self.read, daemon=True).start()

    def read(self):
        """One reader owns the stream, including server-initiated requests during import."""
        output = self.server.stdout
        try:
            while header := output.readline():
                if not header.lower().startswith(b'content-length:'):
                    continue
                length = int(header.split(b':')[1])
                while output.readline().strip():
                    pass
                self.responses.put(json.loads(output.read(length)))
        finally:
            self.responses.put(None)

    def send(self, **request):
        data = json.dumps(dict(jsonrpc='2.0', **request)).encode()
        self.server.stdin.write(f'Content-Length: {len(data)}\r\n\r\n'.encode() + data)
        self.server.stdin.flush()

    def notify(self, method, **params):
        self.send(method=method, params=params)

    def call(self, method, **params):
        self.sequence += 1
        self.send(id=self.sequence, method=method, params=params)
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            msg = self.responses.get(timeout=max(.01, deadline - time.monotonic()))
            if msg is None:
                raise EOFError('Kotlin LSP closed stdout')
            if 'method' in msg:
                data = msg.get('params') or {}
                if 'id' in msg:
                    answer = [None] * len(data['items']) if msg['method'] == 'workspace/configuration' else None
                    self.send(id=msg['id'], result=answer)
                if msg['method'] == 'textDocument/publishDiagnostics':
                    self.published[data['uri']] = data
                if msg['method'] in ('window/showMessage', 'window/logMessage'):
                    print(str(data)[:240], file=sys.stderr)
            elif msg.get('id') == self.sequence:
                if 'error' in msg:
                    print(method, msg['error']['message'][:300], file=sys.stderr)
                    return {'protocolError': msg['error']}
                return msg['result']
        raise TimeoutError(method)

    def initialize(self):
        document = dict(diagnostic={}, hover=dict(contentFormat=['markdown']),
                        definition=dict(linkSupport=True), typeDefinition=dict(linkSupport=True),
                        completion=dict(completionItem=dict(snippetSupport=True)),
                        codeAction=dict(codeActionLiteralSupport=dict(codeActionKind=dict(valueSet=['quickfix']))))
        result = self.call('initialize', processId=os.getpid(), rootUri=self.root.as_uri(),
                           workspaceFolders=[dict(uri=self.root.as_uri(), name=self.root.name)],
                           capabilities=dict(textDocument=document))
        self.notify('initialized')
        return result['capabilities']

    def close(self):
        try:
            self.call('shutdown')
            self.notify('exit')
            self.server.stdin.close()
            self.server.wait(8)
        except (BrokenPipeError, EOFError, subprocess.TimeoutExpired, TimeoutError, queue.Empty):
            self.server.terminate()
            self.server.wait(10)


class Document:
    def __init__(self, client, case):
        self.client = client
        path, = (client.root / case / 'src/main/kotlin').rglob('*.kt')
        self.doc = dict(uri=path.as_uri())
        self.source = path.read_text()
        self.version = 1
        client.notify('textDocument/didOpen', textDocument=dict(**self.doc, languageId='kotlin',
                                                              version=1, text=self.source))

    def change(self, text):
        self.version += 1
        self.client.notify('textDocument/didChange', textDocument=dict(**self.doc, version=self.version),
                           contentChanges=[dict(text=text)])

    def diagnostics(self, expect_error=False):
        # Pull diagnostics may return an empty list while the IDE daemon is still analyzing.
        # Wait for edits to settle and require a real error in the negative controls.
        time.sleep(.8)
        deadline = time.monotonic() + (9 if expect_error else 3)
        while True:
            report = self.get('diagnostic')
            pushed = self.client.published.get(self.doc['uri'], {})
            if pushed.get('version') == self.version and not report.get('items'):
                report = dict(kind='push', items=pushed['diagnostics'])
            errors = [item for item in report.get('items', []) if item.get('severity') == 1]
            if bool(errors) == expect_error or time.monotonic() >= deadline or 'protocolError' in report:
                return report
            time.sleep(.6)

    def get(self, method, pos=None, **kw):
        if pos:
            kw['position'] = dict(line=pos[0], character=pos[1])
        return self.client.call('textDocument/' + method, textDocument=self.doc, **kw)


def record(name, result):
    print(json.dumps([name, result], ensure_ascii=False), flush=True)
    return result


def check_opt_in(doc, case, diagnostic):
    """Apply the official function-level edit in memory only, then test undo."""
    actions = record(case + '.actions', doc.get('codeAction', range=diagnostic['range'],
                     context={'diagnostics': [diagnostic], 'only': ['quickfix']}))
    function = 'duplicate' if case == 'OI-005' else 'projection'
    for item in actions or []:
        if item.get('title') != f"Opt in for 'UnsafeProjectionOverride' on '{function}'":
            continue
        command = item['command']
        if command['command'] != 'applyModCommand':
            return
        change, *versions = command['arguments']
        if versions and (len(versions) != 1 or set(versions[0]) != {doc.doc['uri']}):
            raise ValueError('Unexpected file version guard')
        if change['fileUrl'] != doc.doc['uri'] or not change['kind'].endswith('.UpdateFileText'):
            raise ValueError('Unexpected edit target')
        text = doc.source.encode('utf-16-le')
        limit = len(text)
        for edit in sorted(change['edits'], key=lambda edit: edit['from'], reverse=True):
            start, end = edit['from'] * 2, edit['to'] * 2
            if not 0 <= start <= end <= limit:
                raise ValueError('Invalid edit offsets')
            text = text[:start] + edit['text'].encode('utf-16-le') + text[end:]
            limit = start
        updated = text.decode('utf-16-le')
        if '@OptIn(UnsafeProjectionOverride::class)' not in updated:
            raise ValueError('Marker missing')
        doc.change(updated)
        record(case + '.fixed', doc.diagnostics())
        doc.change(doc.source)
        record(case + '.undo', doc.diagnostics(True))
        return


def ready_document(client):
    capabilities = client.initialize()
    record('providers', {k: capabilities.get(k) for k in ('diagnosticProvider', 'codeActionProvider')})
    doc = Document(client, 'OI-002')
    deadline = time.monotonic() + 150
    while True:
        hover = doc.get('hover', (5, 9))
        if 'KronosSelectResult_' in str(hover) or time.monotonic() > deadline:
            break
        if 'Person' in str(hover) and 'uid' in str(doc.get('diagnostic')):
            break
        time.sleep(2)
    # A responsive hover precedes diagnostic indexing. Wait for a deliberate,
    # unsaved error, then restore the document before testing normal semantics.
    doc.change(doc.source + '\nfun probeReady() = kronosProbeUnresolved()\n')
    deadline = time.monotonic() + 150
    while True:
        ready = doc.get('diagnostic')
        if 'kronosProbeUnresolved' in str(ready):
            break
        if time.monotonic() > deadline:
            raise TimeoutError('Kotlin diagnostics never observed the unsaved control')
        time.sleep(1)
    doc.change(doc.source)
    return doc


def probe(client):
    doc = ready_document(client)
    record('row', doc.get('hover', (5, 9)))
    record('diagnostic', doc.diagnostics(False))
    for name, pos in [('use', (6, 21)), ('uid', (6, 25)), ('name', (7, 29))]:
        for method in ('hover', 'definition', 'typeDefinition'):
            record(name + '.' + method, doc.get(method, pos))
    doc.change(doc.source.replace('row.uid', 'row.'))
    record('completion', doc.get('completion', (6, 24)))
    doc.change(doc.source.replace('row.uid', 'row.missing'))
    record('missing', doc.diagnostics(True))
    renamed = doc.source.replace('alias("uid")', 'alias("account")')
    doc.change(renamed)
    record('oldAlias', doc.diagnostics(True))
    doc.change(renamed.replace('row.uid', 'row.account'))
    record('newAlias', doc.diagnostics(False))
    doc.change(doc.source)
    record('undo', doc.diagnostics(False))
    for case in ('OI-005', 'OI-032'):
        if not (client.root / case).exists():
            continue
        other = Document(client, case)
        result = record(case, other.diagnostics(True))
        for diagnostic in result.get('items', []):
            if diagnostic.get('severity') == 1:
                check_opt_in(other, case, diagnostic)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('server', type=Path)
    parser.add_argument('project', type=Path)
    args = parser.parse_args()
    session = Client(args.server, args.project)
    try:
        probe(session)
    finally:
        session.close()
