#!/usr/bin/env python3
"""Check typed overloads, conflict ranges and a binary-only model over real stdio LSP."""

import argparse
import asyncio
import hashlib
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from urllib.request import url2pathname
from zipfile import ZipFile

# The verifier runs with -I. Import only the adjacent protocol harness.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from lsp_smoke import Inputs, environment, index, opened, require, run

ENTITY = 'binary/fixture/BinaryPerson.class'


def compile_fixture(directory, inputs, timeout):
    """Mirror the JetBrains fixture's plain JVM compilation, without either FIR plugin.

    A pre-existing BinaryPerson would make the test vacuous. Compile the locked
    input outside the module and remove its source before opening the consumer.
    """
    classpath = os.environ['KRONOS_PROJECT_CP']
    for item in classpath.split(os.pathsep):
        entry = Path(item)
        if entry.is_dir():
            require(not (entry / ENTITY).exists(), 'OI-041: duplicate BinaryPerson on classpath')
        else:
            with ZipFile(entry) as archive:
                require(ENTITY not in archive.namelist(), 'OI-041: duplicate BinaryPerson on classpath')

    name, text, _ = inputs.get('OI-041', 'compile-dependency')
    require(name == 'BinaryPerson.kt', 'OI-041: unexpected dependency input')
    source = directory / name
    source.write_bytes(text.encode('utf-8'))
    binary = directory / 'binary-entity.jar'
    java = Path(os.environ.get('JAVA_HOME', '/usr')) / 'bin/java'
    require(java.is_absolute() and java.is_file(), 'OI-041: invalid compiler Java executable')
    command = [
        str(java), '-Dfile.encoding=UTF-8', '-Djava.awt.headless=true',
        f'-Duser.home={directory}', f'-Djava.io.tmpdir={directory}',
        '-classpath', os.environ['KRONOS_COMPILER_CP'], 'org.jetbrains.kotlin.cli.jvm.K2JVMCompiler',
        '-no-stdlib', '-no-reflect', '-classpath', classpath, '-jvm-target', '17',
        '-d', str(binary), str(source),
    ]
    result = subprocess.run(
        command, cwd=directory, timeout=timeout, stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        env={'HOME': str(directory), 'TMPDIR': str(directory), 'LANG': 'C.UTF-8', 'PATH': '/usr/bin:/bin'},
    )
    require(result.returncode == 0 and binary.is_file(),
            f'OI-041: dependency compilation failed: {result.stdout[-12000:].decode("utf-8", "replace")}')
    source.unlink()
    with ZipFile(binary) as archive:
        entries = archive.namelist()
        require(entries.count(ENTITY) == 1 and not any(n.endswith(('.kt', '.kts')) for n in entries),
                'OI-041: expected only a binary model without Kotlin sources')
    print('OI-041 dependency sha256=' + hashlib.sha256(binary.read_bytes()).hexdigest(), flush=True)
    return binary


async def editor_diagnostics(client, inputs, workspace):
    """First demand the exact failing selector, then accept clean typed overloads."""
    async with opened(client, inputs, 'OI-005', workspace) as doc:
        rows = await client.diagnostics(doc.uri, doc.version)
        errors = [row for row in rows if row.get('severity', 1) == 1]
        require(len(errors) == 1, f'OI-005: expected one error, received {rows}')
        conflict, = errors
        require(conflict.get('severity') == 1 and conflict.get('source') == 'Kronos'
                and 'Projection output names conflict' in conflict['message'],
                f'OI-005: missing projection conflict: {conflict}')
        # The leftJoin condition also mentions company.id. Only the projection's id is invalid.
        start = doc.text.index('company.id]', doc.text.index('.select')) + len('company.')
        span = conflict['range']
        actual = index(doc.text, span['start']), index(doc.text, span['end'])
        require(actual == (start, start + 2), f'OI-005: expected id at {start}, got {actual}')
        print('OI-005 LSP: one projection error at the second id', flush=True)

    async with opened(client, inputs, 'OI-003', workspace) as doc:
        require(doc.text.count('.select<SourceRow, TargetRow>') == 2, 'OI-003: expected both overloads')
        await doc.clean()
        print('OI-003 LSP: no typed-select errors. Editor intentions remain unverified.', flush=True)


async def binary(client, inputs, workspace):
    """Require nullable Int documentation and a navigable Kotlin member for the binary model."""
    async with opened(client, inputs, 'OI-041', workspace) as doc:
        require(set(workspace.rglob('*.kt')) == {doc.path}, 'OI-041: unexpected module Kotlin source')
        await doc.clean()
        hover = await doc.hover('uid', 'Int?')
        require(re.search(r'public final var uid:\s*(?:kotlin\.)?Int\?(?!\w)', hover),
                f'OI-041: wrong uid declaration in hover: {hover}')
        link = re.search(r'\]\((file://[^)]+)\)', hover)
        require(link and 'KronosSelectResult_' in hover, 'OI-041: missing result class link')
        uri = urlsplit(link[1])
        require(not uri.netloc and Path(url2pathname(uri.path)).is_file(), 'OI-041: unreadable hover link')
        text, target = await doc.declaration()
        require(target.strip('`') == 'uid', f'OI-041: unexpected definition target {target!r}')
        require(re.search(r'\b(?:val|var)\s+uid\s*:\s*(?:kotlin\.)?Int\?', text.replace('`', '')),
                'OI-041: missing uid: Int? in Kotlin definition')
        print('OI-041 LSP: binary consumer clean, uid: Int? hover, link and definition', flush=True)


def main(timeout):
    """Keep the binary classpath in its own server lifetime and restore caller state."""
    workspace = environment()
    asyncio.run(run(timeout, editor_diagnostics))
    with TemporaryDirectory(prefix='kronos-binary-') as tmp:
        directory = Path(tmp).resolve()
        require(not directory.is_relative_to(workspace), 'OI-041: use a temporary directory outside the module')
        jar = compile_fixture(directory, Inputs(), timeout)
        original = os.environ['KRONOS_PROJECT_CP']
        try:
            os.environ['KRONOS_PROJECT_CP'] = original + os.pathsep + str(jar)
            asyncio.run(run(timeout, binary))
        finally:
            os.environ['KRONOS_PROJECT_CP'] = original
    print('Protocol checks only. No OpenIDEA host, PSI or intention verification.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--timeout', type=int, default=120, help='Seconds per compiler or protocol operation')
    options = parser.parse_args()
    if options.timeout <= 0:
        parser.error('--timeout must be positive')
    main(options.timeout)
