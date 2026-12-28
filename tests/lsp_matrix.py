#!/usr/bin/env python3
"""Additional LSP protocol checks. No OpenIDEA desktop or host parity claims."""

import argparse
import asyncio
from pathlib import Path
import sys

# The installed-launcher check uses python -I, which excludes the test directory.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from lsp_smoke import index, opened, require, run


# Exercise diagnostic-producing inputs before trusting any empty diagnostic lists.
# These are deliberately explicit: a changed helper or missing ID must fail review.
DIAGNOSTICS = (21, 22, 24, 25, 26, 27, 28, 30, 31, 32, 33)
COMPLETIONS = (7, 9, 13, 15)
NO_ERRORS = (2, 4, 6, 8, 10, 11, 12, 14, 16, 17, 18, 19, 23, 29)


async def diagnostic(doc, expected):
    """Require one source-mapped diagnostic at the final matching expression.

    The Kotlin CLI supplies a starting position. A token range must intersect the
    intended expression. This cannot establish an exact editor highlight extent.
    """
    rows = await doc.client.diagnostics(doc.uri, doc.version)
    severity = {'ERROR': 1, 'WARNING': 2, 'INFORMATION': 3}[expected['severity']]
    matches = [row for row in rows if row.get('source') == 'Kronos'
               and row.get('severity') == severity and expected['messageContains'] in row['message']]
    require(len(matches) == expected['occurrences'] == 1, f'{doc.key}: diagnostic mismatch {rows}')
    match, = matches
    require(not expected['otherErrors'] and all(row is match or row.get('severity') in (2, 3, 4)
                                                for row in rows), f'{doc.key}: extra errors {rows}')
    token = expected['overlapLast']
    start = doc.text.rindex(token)
    left = index(doc.text, match['range']['start'])
    right = index(doc.text, match['range']['end'])
    require(left < right and left < start + len(token) and right > start,
            f'{doc.key}: diagnostic outside final {token!r}')
    if doc.key in ('OI-021', 'OI-022'):
        # Observer ranges are precise. Do not accept the import or first entity select.
        code = 'KRONOS_DERIVED_TABLE'
        message = 'This select creates a derived table (subquery in FROM).'
        related = [row for row in rows if row.get('code') == code
                   or expected['messageContains'] in row['message']]
        require(related == [match] and match.get('code') == code and match['message'] == message
                and severity == 3 and token == 'select' and (left, right) == (start, start + len(token)),
                f'{doc.key}: expected exactly one INFO on the final select token')


async def check(doc, case):
    """Check only the upstream assertion for this input, never synthetic pass flags."""
    kind, expected = case['kind'], case['assertions']
    number = int(doc.key.split('-')[1])
    if number in DIAGNOSTICS:
        require(kind == 'assertEditorDiagnostic', f'{doc.key}: review changed diagnostic contract')
        await diagnostic(doc, expected)
        if number in (21, 22):
            return 'one KRONOS_DERIVED_TABLE INFO at the exact final select token'
        return f"{expected['severity']} message, multiplicity, overlap and absence of other errors"
    if number in COMPLETIONS:
        require(kind == 'assertCompletion' and expected['include'], f'{doc.key}: missing completion terms')
        await doc.completion(expected['include'], expected['exclude'])
        return 'required and excluded completion labels'
    # OI-002 directly inspects editor errors rather than using assertNoEditorErrors.
    if number == 2:
        require(kind == 'hostProcedure' and case['method'] == 'testProjectionTypesAndBracketSyntaxAreRecognized',
                'OI-002: review changed host procedure')
    else:
        require(kind == 'assertNoEditorErrors' and expected == {'errors': []},
                f'{doc.key}: review changed no-error contract')
    await doc.clean()
    return 'versioned diagnostics contain no errors (no independent type introspection)'


async def matrix(client, inputs, workspace):
    """Run all selected inputs, close each file, and keep failures visible by stable ID."""
    ids = [f'OI-{n:03}' for n in DIAGNOSTICS + COMPLETIONS + NO_ERRORS]
    require(len(ids) == len(set(ids)) == 29, 'Unexpected matrix size or duplicate case')
    for key in ids:
        print(f'{key} {inputs.cases[key]["method"]}', flush=True)
        async with opened(client, inputs, key, workspace) as doc:
            observation = await check(doc, inputs.cases[key])
        print(f'{key} LSP observation: {observation}', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--timeout', type=int, default=120, help='Seconds per LSP response or diagnostics update')
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error('--timeout must be positive')
    asyncio.run(run(args.timeout, matrix))
