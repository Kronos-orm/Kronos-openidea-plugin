"""Collect the actual responses for the shared KEFS cases on the stock Kotlin LSP.

An LSP response cannot prove that OpenIDEA opened a virtual document or disposed a
project. Such procedures are recorded for desktop inspection, never marked as passed.
"""
import argparse
import json
from pathlib import Path
import re
import sys

from probe import Client, Document, ready_document, record
from project import INPUTS


def position(text, offset):
    prefix = text.encode('utf-16-le')[:2 * offset].decode('utf-16-le')
    return prefix.count('\n'), len(prefix.rsplit('\n', 1)[-1].encode('utf-16-le')) // 2


def check_diagnostic(report, expected, text):
    severity = {'ERROR': 1, 'WARNING': 2, 'INFORMATION': 3}[expected['severity']]
    token = expected['overlapLast']
    offset = text.rindex(token)
    start = len(text[:offset].encode('utf-16-le')) // 2
    end = start + len(token.encode('utf-16-le')) // 2
    matches = []
    for diagnostic in report['items']:
        span = diagnostic['range']
        left, right = [(span[key]['line'], span[key]['character']) for key in ('start', 'end')]
        if (diagnostic.get('severity') == severity and expected['messageContains'] in diagnostic['message']
                and left < position(text, end) and right > position(text, start)):
            matches.append(diagnostic)
        elif diagnostic.get('severity') == 1:
            return False
    return len(matches) == expected['occurrences']


def inspect(case, doc):
    kind, expected = case['kind'], case['assertions']
    key = case['id']
    fixture = next(x for x in case['inputs'] if x['role'] in ('editor', 'edit-0', 'surviving'))
    offset = fixture.get('caretOffsetUtf16')
    pos = position(doc.source, offset) if offset is not None else None
    if kind == 'assertCompletion' or key == 'OI-001':
        result = record(key + '.completion', doc.get('completion', pos)) or []
        items = result.get('items', []) if isinstance(result, dict) else result
        names = {item['label'] for item in items}
        include = expected.get('include', ['uid', 'name'])
        return set(include) <= names and not set(expected.get('exclude', [])) & names
    if kind in ('assertNoEditorErrors', 'assertEditorDiagnostic') or pos is None:
        report = record(key + '.diagnostic', doc.get('diagnostic'))
        if kind == 'assertNoEditorErrors':
            return not any(x.get('severity') == 1 for x in report['items'])
        if kind == 'assertEditorDiagnostic':
            return check_diagnostic(report, expected, doc.source)
        return None
    hover = record(key + '.hover', doc.get('hover', pos))
    if kind == 'assertPropertyDocumentation':
        text = (hover or {}).get('contents', {}).get('value', '')
        return re.search(r'\b' + re.escape(expected['property']) + r'\b', text) is not None and expected['type'] in text
    for method in ('definition', 'typeDefinition'):
        record(key + '.' + method, doc.get(method, pos))
    return None


def matrix(client):
    doc = ready_document(client)
    results = {}
    cases = json.loads((INPUTS.parent / 'manifest.json').read_text())['cases']
    for case in cases:
        key = case['id']
        if not (client.root / key).is_dir():
            results[key] = 'not run'
            continue
        current = doc if key == 'OI-002' else Document(client, key)
        try:
            matched = inspect(case, current)
            results[key] = {True: 'matched', False: 'mismatch', None: 'needs host check'}[matched]
        except (ValueError, KeyError, TypeError) as error:
            record(key + '.error', str(error))
            results[key] = 'error'
        finally:
            client.notify('textDocument/didClose', textDocument=current.doc)
    record('matrix', results)
    return not any(value in ('mismatch', 'error') for value in results.values())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('server', type=Path)
    parser.add_argument('project', type=Path)
    args = parser.parse_args()
    session = Client(args.server, args.project)
    try:
        sys.exit(0 if matrix(session) else 1)
    finally:
        session.close()
