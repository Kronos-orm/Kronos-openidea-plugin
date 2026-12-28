#!/usr/bin/env python3
"""Synchronize source material, never editor execution results (Python 3.8+)."""

import argparse
import csv
import hashlib
import json
from pathlib import Path
import re
import sys
from textwrap import dedent


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'contracts'
FIXTURE = Path('kronos-testing/ide/src/test/kotlin/com/kotlinorm/ide/KefsProjectionFixtureTest.kt')
SCRIPT = Path('scripts/ide.main.kts')
SUITE = 'com.kotlinorm.ide.KefsProjectionFixtureTest'
TEST = re.compile(r'^    fun (test\w+)\(\)', re.M)
RAW = re.compile(r'"""(.*?)"""', re.S)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def unique(items, label):
    seen = set()
    for item in items:
        require(item not in seen, f'Duplicate {label}: {item}')
        seen.add(item)
    return seen


def one(pattern, text):
    matches = re.findall(pattern, text, re.S)
    require(len(matches) == 1, f'Expected one occurrence of {pattern}, got {len(matches)}')
    return matches[0]


def registry():
    """IDs are assigned by review, never by fixture ordering or by sorting method names."""
    with (OUT / 'ids.tsv').open(encoding='utf-8', newline='') as f:
        rows = list(csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE))
    require(rows, 'Empty ID registry')
    unique([row['id'] for row in rows], 'ID')
    unique([row['method'] for row in rows], 'method')
    for row in rows:
        require(re.fullmatch(r'OI-[0-9]{3,}', row['id']), f'Invalid ID: {row}')
        require(row['scenario'].strip() and len(row) == 3, f'Invalid registry entry: {row}')
    return rows


def methods(fixture, script, rows):
    """Require exact parity before extracting any inputs. Unknown forms need explicit support."""
    require(one(r'val ideSuite = "([^"]+)"', script) == SUITE, 'Unexpected suite')
    block = one(r'val ideRequiredTests = setOf\((.*?)\n\)', script)
    required = re.findall(r'"(test\w+)"', block)
    require(not re.sub(r'"test\w+"|[\s,]', '', block), 'Unrecognized ideRequiredTests syntax')
    tests = list(TEST.finditer(fixture))
    names = unique([match[1] for match in tests], 'fixture method')
    all_names = re.findall(r'^\s*fun\s+(test\w+)\s*\(', fixture, re.M)
    for label, other in [('test declarations', unique(all_names, 'test declaration')),
                         ('ideRequiredTests', unique(required, 'required test')),
                         ('ids.tsv', {row['method'] for row in rows})]:
        require(names == other, f'{label}: missing {sorted(names-other)}, extra {sorted(other-names)}')
    result = {}
    for match in tests:
        # Current fixture uses one indented closing brace or a triple-quoted helper argument.
        # Never silently cross into another method if its signature or formatting changes.
        tail = fixture[match.start():]
        closer = r'^    }$' if tail.splitlines()[0].endswith('{') else r'^    """[^\n]*\)$'
        end = re.search(closer, tail, re.M)
        require(end and not TEST.search(tail, 1, end.end()), f'Check method boundaries for {match[1]}')
        result[match[1]] = (fixture.count('\n', 0, match.start()) + 1, tail[:end.end()])
    return result


def trim(text):
    """Match trimIndent on the fixture's space-indented multiline strings."""
    return dedent(text[1:] if text.startswith('\n') else text).rstrip('\n')


def expectations(method):
    """Extract structured arguments, keeping the original method and helper bodies authoritative."""
    helper = re.search(r'\(\) = (assert\w+)\(', method)
    if not helper:
        return 'hostProcedure', {'source': 'method'}
    name = helper[1]
    tail = method.rsplit('"""', 1)[1]
    args = re.findall(r'"([^"]*)"', tail)
    if name == 'assertNoEditorErrors':
        return name, {'errors': []}
    if name == 'assertCompletion':
        groups = re.findall(r'setOf\((.*?)\)', tail)
        require(1 <= len(groups) <= 2, 'Unsupported completion lists')
        parts = [re.findall(r'"(\w+)"', group) for group in groups]
        return name, {'include': parts[0], 'exclude': parts[1] if len(parts) > 1 else []}
    if name == 'assertEditorDiagnostic':
        severity = re.findall(r'HighlightSeverity\.(\w+)', tail)
        message, fragment = args
        return name, {'messageContains': message, 'severity': severity[0] if severity else 'ERROR',
                      'overlapLast': fragment, 'occurrences': 1, 'otherErrors': []}
    require(name in ('assertPropertyDocumentation', 'assertDeclarationNavigation') and len(args) == 1,
            f'Unsupported helper: {name}')
    return name, {'property': args[0], 'type': 'Int?'}


def inputs(key, method, template):
    """Yield role, original file name and marked text. Keep lifecycle steps isolated by role.

    A host runner must execute the method's sequence, including edits and disposal. Writing all
    these files to one project would conflate editor states and duplicate model declarations.
    """
    def source(body):
        # Kotlin interpolates the trimmed body *before* trimming the surrounding template.
        return trim(template.replace('${body.trimIndent()}', trim(body)))

    # Typed-select also contains a single-line regex literal used to locate the identifiers.
    blocks = [block for block in RAW.findall(method) if '\n' in block]
    if key == 'OI-049':
        require(not blocks and 'KefsSettings' in method, 'Review settings procedure')
        return  # Settings round-trip has no editor buffer.
    if key == 'OI-048':
        body, = blocks
        declarations = '\n'.join(trim(body).replace('$index', str(i)) for i in range(10))
        yield 'editor', 'TenColdProjections.kt', source(declarations + '\nprintln(row9.u<caret>id9)')
        return
    if key == 'OI-044':
        body, = blocks
        initial = source(body).replace('row.uid0', 'row.u<caret>id0')
        for i in range(5):
            yield f'edit-{i}', 'navigation/Editable.kt', initial.replace('uid0', f'uid{i}').replace('id0', f'id{i}')
        yield 'probe-after-deletion', 'navigation/Probe.kt', 'class NavigationProbe'
        yield 'recreated', 'navigation/Editable.kt', initial
        return
    if key == 'OI-041':
        binary, body = blocks
        yield 'compile-dependency', 'BinaryPerson.kt', trim(binary)
        yield 'editor', 'BinaryEntityProjection.kt', source(body)
        return
    if key == 'OI-045':
        body, preview = blocks
        yield 'editor', 'PhysicalProjection.kt', source(body)
        yield 'nonphysical-context', 'PreviewContext.kt', 'val previewContext = 0'
        for i in range(3):
            text = trim(preview).replace('$alias', f'previewLabel{i}').replace('$index', str(i))
            yield f'preview-{i}', f'Preview{i}.kt', text.replace('row.preview', 'row.<caret>preview')
        return
    if key == 'OI-047':
        closing, live = blocks
        yield 'independent-setup', 'PluginLoading.kt', 'package probe.loading'
        yield 'independent', 'ClosingProjection.kt', source(closing)
        yield 'surviving', 'LiveProjectAfterClose.kt', source(live)
        return
    body, = blocks
    filename = one(r'\("([\w]+\.kt)", """', method)
    text = trim(body) if 'configureByText(' in method else source(body)
    yield 'editor', filename, text
    if key == 'OI-042':
        edited = text.replace('it.id.alias("uid")', 'it.name.alias("label")').replace(
            'val value: Int? = row.u<caret>id', 'val value: String? = row.la<caret>bel')
        require('row.la<caret>bel' in edited, 'Review edit operation')
        yield 'edited', filename, edited
        yield 'completion', filename, edited.replace('row.la<caret>bel', 'row.<caret>')


def materialize(main):
    """Derive every managed byte from the same working-tree read, including uncommitted edits."""
    files = {}
    fixture_data = (main / FIXTURE).read_bytes()
    script_data = (main / SCRIPT).read_bytes()
    fixture = fixture_data.decode('utf-8')
    rows = registry()
    parsed = methods(fixture, script_data.decode('utf-8'), rows)
    reviewed = json.loads((OUT / 'procedure-lock.json').read_text(encoding='utf-8'))
    require(set(reviewed) == {'OI-041', 'OI-042', 'OI-044', 'OI-045', 'OI-047', 'OI-048', 'OI-049'},
            'Review special procedure coverage before updating procedure-lock.json')
    template = one(r'private fun sourceText\(body: String\): String = """(.*?)"""\.trimIndent', fixture)
    require(template.count('${body.trimIndent()}') == 1, 'Unknown sourceText interpolation')
    ref = 'reference/' + FIXTURE.name
    files[ref] = fixture_data
    manifest = {'schemaVersion': 1, 'suite': SUITE, 'purpose': 'sourceContractsOnly', 'sources': {
        'fixture': {'path': str(FIXTURE), 'sha256': sha(fixture_data), 'snapshot': ref},
        'verifier': {'path': str(SCRIPT), 'sha256': sha(script_data)},
    }, 'cases': []}
    for row in rows:
        key = row['id']
        start, method = parsed[row['method']]
        # Changed edit or lifecycle steps can invalidate the manually expanded input sequence.
        if key in reviewed:
            actual = sha(method.encode())
            require(actual == reviewed[key], f'Review {key} input expansion for method SHA-256 {actual}')
        kind, assertions = expectations(method)
        case = dict(row, sourceLine=start, endLine=start + method.count('\n'),
                    methodSha256=sha(method.encode()), kind=kind, assertions=assertions, inputs=[])
        for role, name, text in inputs(key, method, template):
            require(text.count('<caret>') <= 1 and '$' not in text, f'Review interpolation: {key}')
            prefix, marker, suffix = text.partition('<caret>')
            data = (prefix + suffix).encode('utf-8')
            path = f'inputs/{key}/{role}/{name}'
            require(path not in files and data, f'Invalid input: {path}')
            files[path] = data
            case['inputs'].append({'role': role, 'path': path, 'fileName': name, 'sha256': sha(data),
                                   'caretOffsetUtf16': len(prefix.encode('utf-16-le')) // 2 if marker else None})
        manifest['cases'].append(case)
    files['manifest.json'] = (json.dumps(manifest, indent=2, ensure_ascii=False) + '\n').encode()
    return files


def sync(main, write):
    """Report drift and stale files. Never delete extras or treat host evidence as generated output."""
    files = materialize(main)
    managed = [OUT / 'inputs', OUT / 'reference']
    for folder in managed:
        require(not folder.is_symlink(), f'Unexpected symlink: {folder}')
        for file in folder.rglob('*'):
            require(not file.is_symlink(), f'Unexpected symlink: {file}')
            if file.is_file():
                require(str(file.relative_to(OUT)) in files, f'Stale file, review before removing: {file}')
    differences = []
    for relative, data in files.items():
        path = OUT / relative
        require(not path.is_symlink(), f'Unexpected symlink: {path}')
        if not path.is_file() or path.read_bytes() != data:
            differences.append(relative)
            if write:
                path.parent.mkdir(exist_ok=True, parents=True)
                path.write_bytes(data)
    if differences and not write:
        raise ValueError('Out-of-date contract material:\n' + '\n'.join(differences))
    print(f'{len(files) - 2} source buffers, {len(differences)} changed files. No editor execution.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--main', type=Path, default=ROOT.parent / 'Kronos-orm')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--check', action='store_true', help='Compare all generated bytes (default)')
    mode.add_argument('--write', action='store_true', help='Regenerate reviewed source material')
    args = parser.parse_args()
    try:
        sync(args.main, args.write)
    except (ValueError, OSError, KeyError) as exc:
        sys.exit(f'Contract sync failed: {exc}')


if __name__ == '__main__':
    main()
