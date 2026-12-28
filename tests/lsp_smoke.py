#!/usr/bin/env python3
"""Exercise the real Kotlin projection server over LSP, independently of the OpenIDEA UI."""

import argparse
import asyncio
from contextlib import asynccontextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from urllib.request import url2pathname


ROOT = Path(__file__).resolve().parents[1]
CONTRACTS = ROOT / 'contracts'


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def position(text, offset):
    """Map an absolute UTF-16 caret to LSP's zero-based line and UTF-16 character."""
    prefix = text.encode('utf-16-le')[:offset * 2].decode('utf-16-le')
    column = len(prefix.rsplit('\n', 1)[-1].encode('utf-16-le')) // 2
    return {'line': prefix.count('\n'), 'character': column}


def index(text, point):
    """Reject coordinates that split a surrogate pair or point outside the document."""
    lines = text.split('\n')
    line, character = point['line'], point['character']
    require(0 <= line < len(lines), f'Line out of bounds: {point}')
    encoded = lines[line].encode('utf-16-le')
    require(0 <= 2 * character <= len(encoded), f'Column out of bounds: {point}')
    return sum(len(s) + 1 for s in lines[:line]) + len(encoded[:2 * character].decode('utf-16-le'))


class Inputs:
    """Only accept material identified in the manifest. No simulated server responses."""

    def __init__(self):
        data = json.loads((CONTRACTS / 'manifest.json').read_bytes())
        self.cases = {case['id']: case for case in data['cases']}
        require(len(self.cases) == len(data['cases']), 'Duplicate contract ID')

    def get(self, key, role='editor'):
        entry, = [item for item in self.cases[key]['inputs'] if item['role'] == role]
        data = (CONTRACTS / entry['path']).read_bytes()
        require(hashlib.sha256(data).hexdigest() == entry['sha256'], f'{key}: stale input')
        text = data.decode('utf-8')
        caret = entry['caretOffsetUtf16']
        return entry['fileName'], text, position(text, caret) if caret is not None else None


class Client:
    """A sequential client. Diagnostics may be interleaved with any response."""

    def __init__(self, process, timeout):
        self.server = process
        self.timeout = timeout
        self.sequence = 0
        self.reports = {}

    async def send(self, method, params=None, request=False):
        message = {'jsonrpc': '2.0', 'method': method, 'params': params}
        if request:
            self.sequence += 1
            message['id'] = self.sequence
        data = json.dumps(message, ensure_ascii=False).encode('utf-8')
        self.server.stdin.write(f'Content-Length: {len(data)}\r\n\r\n'.encode() + data)
        await self.server.stdin.drain()

    async def receive(self):
        """Read one complete frame, dispatch versioned diagnostics and reject protocol errors."""
        header = await self.server.stdout.readuntil(b'\r\n\r\n')
        sizes = re.findall(rb'(?im)^Content-Length:\s*(\d+)\r?$', header)
        require(len(sizes) == 1 and 0 < int(sizes[0]) <= 16_777_216, 'Invalid LSP frame')
        message = json.loads(await self.server.stdout.readexactly(int(sizes[0])))
        require(message.get('jsonrpc') == '2.0', 'Missing JSON-RPC version')
        require('error' not in message, f'Server returned an error: {message.get("error")}')
        if message.get('method') == 'textDocument/publishDiagnostics':
            report = message['params']
            self.reports[(report['uri'], report.get('version'))] = report['diagnostics']
        if message.get('method') in ('window/showMessage', 'window/logMessage'):
            require(message['params'].get('type') != 1, message['params']['message'])
        return message

    async def request(self, method, params=None):
        """Time out the full request, even if the server sends unrelated notifications."""
        async def response():
            await self.send(method, params, request=True)
            while True:
                message = await self.receive()
                if 'id' in message:
                    require(message['id'] == self.sequence and 'result' in message,
                            f'Unexpected response during {method}')
                    return message['result']

        return await asyncio.wait_for(response(), self.timeout)

    async def diagnostics(self, uri, version):
        async def report():
            while (uri, version) not in self.reports:
                await self.receive()
            return self.reports.pop((uri, version))

        return await asyncio.wait_for(report(), self.timeout)


class Document:
    """Apply edits to one open document. A fresh URI per case avoids stale diagnostics."""

    def __init__(self, client, inputs, key, workspace):
        self.client, self.inputs, self.key = client, inputs, key
        self.workspace = workspace
        self.version = 0

    async def load(self, role='editor'):
        """Use the real editor lifecycle. Edits stay unsaved until the document closes."""
        name, text, caret = self.inputs.get(self.key, role)
        self.version += 1
        require(Path(name).name == name and name.endswith('.kt'), 'Expected a single Kotlin filename')
        path = self.workspace / name
        if self.version == 1:
            self.path = path
            self.uri = path.as_uri()
            with path.open('x', encoding='utf-8', newline='') as source:
                source.write(text)
            await self.client.send('textDocument/didOpen', {'textDocument': {
                'uri': self.uri, 'languageId': 'kotlin', 'version': 1, 'text': text}})
        else:
            require(path == self.path, 'Edit switched document')
            await self.client.send('textDocument/didChange', {
                'textDocument': {'uri': self.uri, 'version': self.version},
                'contentChanges': [{'text': text}]})
        self.text, self.caret = text, caret

    async def query(self, method):
        require(self.caret is not None, f'{self.key}: no caret for {method}')
        return await self.client.request('textDocument/' + method, {
            'textDocument': {'uri': self.uri}, 'position': self.caret})

    async def clean(self):
        diagnostics = await self.client.diagnostics(self.uri, self.version)
        errors = [item for item in diagnostics if item.get('severity', 1) == 1]
        require(not errors, f'{self.key}: unexpected errors {errors}')

    async def completion(self, include, exclude=()):
        result = await self.query('completion')
        items = result['items'] if isinstance(result, dict) else result
        labels = {item['label'] for item in items}
        require(set(include) <= labels and not set(exclude).intersection(labels),
                f'{self.key}: unexpected completion items {labels}')

    async def hover(self, name, type_name):
        result = await self.query('hover')
        require(result, f'{self.key}: empty hover')
        value = result['contents']['value'].replace('`', '')
        require(re.search(r'\b' + re.escape(name) + r'\b', value) and type_name in value,
                f'{self.key}: expected {name} and {type_name}, got {value}')
        span = result['range']
        require(index(self.text, span['start']) <= index(self.text, self.caret) < index(self.text, span['end']),
                f'{self.key}: hover outside symbol')
        return value

    async def declaration(self):
        """Read the target while the document is still open. Never follow remote URIs."""
        target = await self.query('definition')
        require(target, f'{self.key}: no definition')
        uri = urlsplit(target['uri'])
        require(uri.scheme == 'file' and not uri.netloc, f'{self.key}: expected a local declaration')
        path = Path(url2pathname(uri.path))
        require(path.suffix == '.kt', 'Expected Kotlin source')
        text = self.text if path == self.path else path.read_text(encoding='utf-8')
        span = target['range']
        start, end = index(text, span['start']), index(text, span['end'])
        require(start < end, f'{self.key}: empty definition range')
        if path == self.path:
            # A real alias source is preferable to a generated member, but returning
            # the use site or the whole expression would make navigation misleading.
            alias = self.text.rfind('.alias("', 0, index(self.text, self.caret))
            require(alias >= 0, f'{self.key}: no alias declaration at the definition site')
            name_start = alias + len('.alias("')
            name_end = self.text.index('"', name_start)
            require(start <= name_start < name_end <= end <= name_end + 2,
                    f'{self.key}: definition did not point to the source alias')
        return text, text[start:end]


@asynccontextmanager
async def opened(client, inputs, key, workspace):
    doc = Document(client, inputs, key, workspace)
    await doc.load()
    try:
        yield doc
    finally:
        await client.send('textDocument/didClose', {'textDocument': {'uri': doc.uri}})
        doc.path.unlink()


async def nested_error(doc):
    """Require the one matching FIR error at the inner call, not a generic compiler failure."""
    expected = doc.inputs.cases[doc.key]['assertions']
    start = doc.text.rindex(expected['overlapLast'])
    end = start + len(expected['overlapLast'])
    diagnostics = await doc.client.diagnostics(doc.uri, doc.version)
    errors = [d for d in diagnostics if d.get('severity', 1) == 1]
    require(len(errors) == expected['occurrences'], f'{doc.key}: wrong diagnostics: {errors}')
    error, = errors
    require(error.get('severity') == 1 and expected['messageContains'] in error['message'],
            f'{doc.key}: missing nested aggregate diagnostic')
    span = error['range']
    left, right = index(doc.text, span['start']), index(doc.text, span['end'])
    require(left < right and left < end and right > start, f'{doc.key}: expected inner count() range')


async def smoke(client, inputs, workspace):
    """Probe independent contracts in a single session and edit one document in place.

    Each document is closed before the next opens. This removes duplicate model declarations,
    while retaining the same server process to catch cross-document state leaks.
    """
    async with opened(client, inputs, 'OI-001', workspace) as doc:
        await doc.completion(['uid', 'name'])
        # The local declaration has no qualified access expression. The same
        # inferred type and generated source must be reachable from either token.
        locations = []
        for index_in_file in (doc.text.index('val row') + 4, doc.text.rindex('row.')):
            doc.caret = position(doc.text, index_in_file + 1)
            info = await doc.hover('row', 'KronosSelectResult_')
            require('uid: Int?' in info and 'name: String?' in info, 'missing declaration members')
            locations.extend([await doc.query('definition'), await doc.query('typeDefinition')])
        require(locations[0] and all(loc == locations[0] for loc in locations), 'inconsistent row target')

    async with opened(client, inputs, 'OI-040', workspace) as doc:
        await doc.clean()
        hover = await doc.hover('it', 'KronosSelectResult_')
        text, target = await doc.declaration()
        require(target in hover, 'OI-040: hover and declared receiver type disagree')
        require('KronosSelectResult_' in target, 'OI-040: projected receiver did not open a result class')
        for name, type_name in [('id', 'Int?'), ('name', 'String?')]:
            pattern = r'\b(?:val|var)\s+' + name + r'\s*:\s*(?:kotlin\.)?' + re.escape(type_name)
            require(re.search(pattern, text.replace('`', '')), f'OI-040: missing {name}: {type_name}')

    async with opened(client, inputs, 'OI-035', workspace) as doc:
        await doc.clean()
        hover = await doc.hover('rn', 'Int?')
        require('KronosSelectContext_' in hover, 'OI-035: missing window context type')
        link = re.search(r'\]\((file://[^)]+)\)', hover)
        require(link and Path(url2pathname(urlsplit(link[1]).path)).is_file(),
                'OI-035: window context link is not readable')

    async with opened(client, inputs, 'OI-039', workspace) as doc:
        await doc.clean()
        text, target = await doc.declaration()
        require('rn' in target, 'OI-039: rn navigation missed its declaration')
        if text != doc.text:
            require(re.search(r'\b(?:val|var)\s+rn\s*:\s*(?:kotlin\.)?Int\?', text.replace('`', '')),
                    'OI-039: rn must resolve to a nullable Int property')

    async with opened(client, inputs, 'OI-020', workspace) as doc:
        await nested_error(doc)

    async with opened(client, inputs, 'OI-042', workspace) as doc:
        await doc.clean()
        await doc.hover('uid', 'Int?')
        await doc.load('edited')
        await doc.clean()
        await doc.hover('label', 'String?')
        _, target = await doc.declaration()
        require('label' in target and 'uid' not in target, 'OI-042: stale property navigation')
        await doc.load('completion')
        await doc.completion(['label'], ['uid'])


def environment():
    """Refuse to populate a real project or fall back to an implicit Kotlin installation."""
    for key in ('KRONOS_PROJECT_ROOT', 'KRONOS_COMPILER_CP', 'KRONOS_PROJECT_CP',
                'KRONOS_PLUGIN_JAR', 'KRONOS_OBSERVER_JAR'):
        value = os.environ.get(key)
        require(value, f'Missing {key}')
        for item in value.split(os.pathsep) if key.endswith('_CP') else [value]:
            path = Path(item)
            require(path.is_absolute() and path.exists(), f'{key} requires existing absolute paths')
            if key.endswith('_JAR'):
                require(path.is_file(), f'{key} must be a file')
    workspace = Path(os.environ['KRONOS_PROJECT_ROOT'])
    require(workspace.is_dir() and not workspace.is_symlink() and not any(workspace.iterdir()),
            'KRONOS_PROJECT_ROOT must be an empty, dedicated temporary directory')
    return workspace.resolve()


def isolated_workspace(workspace):
    """Parallel project tests supply empty children of the preflighted disposable root."""
    if workspace is None:
        return environment()
    root = Path(os.environ['KRONOS_PROJECT_ROOT']).resolve(strict=True)
    child = Path(workspace)
    require(child.is_absolute() and child.is_dir() and not child.is_symlink()
            and root in child.resolve().parents and not any(child.iterdir()),
            'Parallel workspaces must be dedicated empty children of KRONOS_PROJECT_ROOT')
    return child.resolve()


async def run(timeout, suite=smoke, workspace=None, *, gui=False):
    """Initialize a real child process, require a clean shutdown and clean up on failure."""
    workspace = isolated_workspace(workspace)
    with TemporaryDirectory(prefix="oi-test-") as scratch:
        env = dict(os.environ, KRONOS_PROJECT_ROOT=str(workspace), TMPDIR=scratch, TMP=scratch, TEMP=scratch)
        if gui:
            require('KRONOS_LSP_BIN' in env, 'GUI launch requires an installed executable')
            env = {key: value for key, value in env.items() if not key.startswith('KRONOS_') and key != 'JAVA_HOME'}
        await run_session(timeout, suite, workspace, env)
        require(not any(Path(scratch).glob("kronos-worker-*")), "JVM working directory left after exit")


async def run_session(timeout, suite, workspace, env):
    """Run the installed language server with a private temporary directory."""
    inputs = Inputs()
    command = [sys.executable, '-E', '-s', '-S', '-B', str(ROOT / 'server/main.py')]
    if 'KRONOS_LSP_BIN' in os.environ:
        launcher = Path(os.environ['KRONOS_LSP_BIN'])
        require(launcher.is_absolute() and launcher.is_file() and launcher.name == ('kronos-openidea.exe' if os.name == 'nt' else 'kronos-openidea'),
                'KRONOS_LSP_BIN must point to the installed kronos-openidea executable')
        command = [str(launcher)]
    server = await asyncio.create_subprocess_exec(
        *command, '--stdio', cwd=str(ROOT),
        env=env,
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE)
    client = Client(server, timeout)
    try:
        uri = workspace.as_uri()
        result = await client.request('initialize', {
            'processId': os.getpid(), 'rootUri': uri,
            'workspaceFolders': [{'uri': uri, 'name': suite.__name__}],
            'capabilities': {'general': {'positionEncodings': ['utf-16']},
                             'textDocument': {'publishDiagnostics': {'versionSupport': True}}}})
        caps = result['capabilities']
        require(caps.get('positionEncoding', 'utf-16') == 'utf-16', 'Expected UTF-16 LSP positions')
        for feature in ('completionProvider', 'hoverProvider', 'definitionProvider'):
            require(caps.get(feature) not in (None, False), f'Missing {feature}')
        await client.send('initialized', {})
        await suite(client, inputs, workspace)
        require(await client.request('shutdown') is None, 'Unexpected shutdown result')
        await client.send('exit')
        server.stdin.close()
        require(await asyncio.wait_for(server.wait(), timeout) == 0, 'Non-zero server exit')
    finally:
        if server.returncode is None:
            server.kill()
            await server.wait()
    print(f'LSP stdio {suite.__name__} completed. No OpenIDEA host, installation or UI verification.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--timeout', type=int, default=120, help='Seconds per LSP response or diagnostics update')
    parser.add_argument('--gui', action='store_true', help='Launch without shell-provided module or JDK settings')
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error('--timeout must be positive')
    asyncio.run(run(args.timeout, gui=args.gui))
