#!/usr/bin/env python3
"""Exercise projection links over stdio. Host PSI, popups and scope counters require separate checks."""

import argparse
import asyncio
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit
from urllib.request import url2pathname

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lsp_smoke import Document, index, opened, position, require, run


async def inspect_projection(doc, root, field, receiver=False):
    """Follow the markdown link and check the exact definition token in the same declaration."""
    token = 'it' if receiver else field
    hover = await doc.hover(token, 'KronosSelectResult_' if receiver else 'Int?')
    link = re.search(r'\[(KronosSelectResult_\w+)\]\((file://[^)]+)\)', hover)
    require(link and 'ERROR CLASS' not in hover, f'{doc.key}: missing projection link in {hover}')
    kind, uri = link.groups()
    signature = f'public final var {field}: Int?'
    summary = f'it: {kind}' if receiver else signature
    require(summary in hover.splitlines(), f'{doc.key}: unexpected signature in {hover}')

    parsed = urlsplit(uri)
    require(not parsed.netloc and not parsed.fragment and not parsed.query, 'Expected a local file')
    path = Path(url2pathname(parsed.path))
    require(path.is_absolute() and path.suffix == '.kt' and path.is_file() and not path.is_symlink()
            and not path.resolve().is_relative_to(root) and not path.stat().st_mode & 0o222,
            f'{doc.key}: link must open a read-only Kotlin declaration outside the project')
    text = path.read_text(encoding='utf-8')
    require(f'public final class {kind}(' in text and signature + ',' in text,
            f'{doc.key}: declaration and hover disagree')
    require(re.findall(r'\bvar (uid\d*):', text) == [field], f'{doc.key}: alias from another projection')
    definition = await doc.query('definition')
    require(definition and definition['uri'] == uri, f'{doc.key}: definition and hover links differ')
    span = definition['range']
    start, end = index(text, span['start']), index(text, span['end'])
    expected = kind if receiver else field
    require(text[start:end] == expected, f'{doc.key}: expected exact declaration token {expected}')
    return path


class NavigationInputs:
    """Run the smoke editor inside the manifest's navigation directory for OI-044."""

    def __init__(self, inputs):
        self.inputs = inputs

    def get(self, key, role):
        name, text, caret = self.inputs.get(key, role)
        require(name in ('navigation/Editable.kt', 'navigation/Probe.kt'), 'Unexpected fixture path')
        return Path(name).name, text, caret


async def edited_projection(client, inputs, root):
    """Change the alias without saving, then delete and recreate the same source path."""
    folder = root / 'navigation'
    folder.mkdir()
    try:
        fixtures = NavigationInputs(inputs)
        previous = None
        for roles in (['edit-' + str(i) for i in range(5)], ['probe-after-deletion'], ['recreated']):
            doc = Document(client, fixtures, 'OI-044', folder)
            try:
                for i, role in enumerate(roles):
                    await doc.load(role)
                    await doc.clean()
                    require(previous is None or not previous.exists(), 'OI-044: stale declaration survived')
                    if role == 'probe-after-deletion':
                        continue
                    previous = await inspect_projection(doc, root, f'uid{i}')
            finally:
                if hasattr(doc, 'uri'):
                    await client.send('textDocument/didClose', {'textDocument': {'uri': doc.uri}})
                    doc.path.unlink(missing_ok=True)
            if doc.caret:
                require(await doc.query('definition') is None and not previous.exists(),
                        'OI-044: closed file still resolves a projection')
    finally:
        folder.rmdir()


async def navigation(client, inputs, workspace):
    """Probe the first request before warming the analyzer and check all ten independent aliases."""
    for key in ('OI-043', 'OI-034', 'OI-037', 'OI-038', 'OI-048'):
        async with opened(client, inputs, key, workspace) as doc:
            await inspect_projection(doc, workspace, 'uid9' if key == 'OI-048' else 'uid', key == 'OI-037')
            await doc.clean()
            if key == 'OI-048':
                for i in range(9):
                    offset = doc.text.index(f'row{i}.uid{i}') + len(f'row{i}.u')
                    doc.caret = position(doc.text, len(doc.text[:offset].encode('utf-16-le')) // 2)
                    await inspect_projection(doc, workspace, f'uid{i}')
    await edited_projection(client, inputs, workspace)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--timeout', type=int, default=120)
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error('--timeout must be positive')
    asyncio.run(run(args.timeout, navigation))
