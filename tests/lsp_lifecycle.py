#!/usr/bin/env python3
"""Exercise OI-045..047 over stdio. This does not run OpenIDEA.

The private kronosPreview flag exercises an unsaved file URI. It cannot create a
contextual PSI chain or prove that any desktop host sets the flag. Watched-file and settings
notifications do not prove the IDE sends module events or releases analysis scopes.
Process shutdown cannot establish disposal of a project inside a surviving host.
Inspect all three in tests/host even when these protocol observations succeed.
"""

import argparse
import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from urllib.request import url2pathname

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lsp_smoke import Document, environment, index, opened, require, run


def local(uri):
    parts = urlsplit(uri)
    require(parts.scheme == 'file' and not parts.netloc, 'Expected local navigation')
    path = Path(url2pathname(parts.path))
    require(path.is_absolute() and path.suffix == '.kt' and not path.is_symlink(),
            'Expected a Kotlin source file')
    return path


async def projection(doc, name='uid', kind='Int?'):
    """Check the linked class and precise definition independently of the hover text."""
    hover = await doc.hover(name, kind)
    link = re.search(r'\]\((file://[^)]+)\)', hover)
    require(link, f'{doc.key}: missing class link')
    popup = local(link[1])
    prop = re.compile(r'\b(?:var|val)\s+' + re.escape(name) + r'\s*:\s*(?:kotlin\.)?'
                      + re.escape(kind) + r'(?![\w?])')
    source = popup.read_text(encoding='utf-8').replace('`', '')
    require('class KronosSelectResult_' in source and prop.search(source),
            f'{doc.key}: class link missing {name}: {kind}')
    location = await doc.query('definition')
    require(location, f'{doc.key}: no definition')
    path = local(location['uri'])
    text = path.read_text(encoding='utf-8')
    span = location['range']
    target = text[index(text, span['start']):index(text, span['end'])]
    require(target.strip('`') == name and prop.search(text.replace('`', '')),
            f'{doc.key}: definition missed {name}: {kind}')
    return path, popup


@asynccontextmanager
async def unsaved(physical, role):
    """Send only an editor buffer. Never create the preview file on disk."""
    doc = Document(physical.client, physical.inputs, physical.key, physical.workspace)
    name, doc.text, doc.caret = doc.inputs.get(doc.key, role)
    require(Path(name).name == name and name.endswith('.kt'), 'Invalid buffer name')
    doc.path = doc.workspace / name
    doc.uri, doc.version = doc.path.as_uri(), 1
    require(not doc.path.exists(), f'{role} already exists')
    await doc.client.send('textDocument/didOpen', {'kronosPreview': True, 'textDocument': {
        'uri': doc.uri, 'languageId': 'kotlin', 'version': doc.version, 'text': doc.text}})
    try:
        await doc.clean()
        yield doc
    finally:
        await doc.client.send('textDocument/didClose', {'textDocument': {'uri': doc.uri}})
        require(not doc.path.exists(), f'{role} was saved')


async def previews(client, inputs, root):
    """Keep the physical document open and revisit it during each temporary projection."""
    changes = []
    async with opened(client, inputs, 'OI-045', root) as physical:
        await physical.clean()
        original, popup = await projection(physical)
        async with unsaved(physical, 'nonphysical-context'):
            for i in range(3):
                async with unsaved(physical, f'preview-{i}') as preview:
                    target, preview_popup = await projection(preview, f'previewLabel{i}', 'String?')
                    current, _ = await projection(physical)
                    require(target not in (original, current), 'OI-045: preview overwrote uid')
                    if current != original or not popup.is_file():
                        changes.append(f'preview-{i}')
                require(await preview.query('definition') is None, 'Closed preview still resolves')
                require(not target.exists() and not preview_popup.exists(),
                        'OI-045: closed preview retained generated views')
        final, _ = await projection(physical)
        require(not changes and final == original and popup.is_file(),
                f'OI-045: physical target or popup invalidated across previews {changes}')


async def reloads(client, inputs, root):
    """Probe module-like and global refresh separately, without reopening the input."""
    async with opened(client, inputs, 'OI-046', root) as doc:
        await doc.clean()
        original, popup = await projection(doc)
        old_text = popup.read_bytes()
        # A sibling file on disk changes while the projected editor stays untouched.
        sibling = root / 'Watched.kt'
        with sibling.open('x', encoding='utf-8') as source:
            source.write('private val externalModuleUpdate = 1\n')
        try:
            await client.send('workspace/didChangeWatchedFiles', {
                'changes': [{'uri': sibling.as_uri(), 'type': 1}]})
            # A request for an unopened file fences the notification without forcing
            # a rebuild of the projection via a new hover or definition request.
            require(await client.request('textDocument/definition', {
                'textDocument': {'uri': sibling.as_uri()},
                'position': {'line': 0, 'character': 0}}) is None, 'Unexpected sibling definition')
            still_readable = popup.is_file() and popup.read_bytes() == old_text
            refreshed, second_popup = await projection(doc)
            await client.send('workspace/didChangeConfiguration', {'settings': {}})
            latest, _ = await projection(doc)
            require(len({original, refreshed, latest}) == 3,
                    'OI-046: refresh reused a stale declaration')
            require(still_readable and second_popup.is_file(),
                    'OI-046: existing documentation link lost on refresh')
            require(not popup.exists() and not original.exists(),
                    'OI-046: retained an obsolete generation across both refreshes')
        finally:
            sibling.unlink()


async def projects(timeout, base):
    """Close one independent LSP with its projection still open. Inspect the other live."""
    disposed = set()

    async def closing(client, inputs, root):
        setup = Document(client, inputs, 'OI-047', root)
        await setup.load('independent-setup')
        await setup.clean()
        doc = Document(client, inputs, 'OI-047', root)
        await doc.load('independent')
        await doc.clean()
        disposed.update(await projection(doc))

    async def survivor(client, inputs, root):
        doc = Document(client, inputs, 'OI-047', root)
        await doc.load('surviving')
        await doc.clean()
        live = await projection(doc)
        with TemporaryDirectory(dir=base) as other:
            await run(timeout, closing, workspace=Path(other))
            require(disposed and disposed.isdisjoint(live), 'OI-047: shared project targets')
            require(not any(p.exists() for p in disposed), 'OI-047: closed process leaked views')
            require(all(p.is_file() for p in live) and await projection(doc) == live,
                    'OI-047: closing the other project invalidated the survivor')

    with TemporaryDirectory(dir=base) as root:
        await run(timeout, survivor, workspace=Path(root))


async def lifecycle(timeout, selected):
    """Run independently so a broken preview cannot hide a project isolation issue."""
    base = environment()
    failures = []
    for key, suite in [('OI-045', previews), ('OI-046', reloads), ('OI-047', projects)]:
        if selected and key not in selected:
            continue
        print(f'{key} protocol observations only', flush=True)
        try:
            if suite is projects:
                await projects(timeout, base)
            else:
                with TemporaryDirectory(dir=base) as root:
                    await run(timeout, suite, workspace=Path(root))
        except Exception as exc:
            failures.append(f'{key}: {type(exc).__name__}: {exc}')
            print(failures[-1], file=sys.stderr, flush=True)
    require(not failures, '\n'.join(failures))
    print('Selected protocol observations complete. Desktop lifecycle remains unverified.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--timeout', type=int, default=120)
    parser.add_argument('--case', choices=('OI-045', 'OI-046', 'OI-047'), action='append')
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error('--timeout must be positive')
    asyncio.run(lifecycle(args.timeout, args.case))
