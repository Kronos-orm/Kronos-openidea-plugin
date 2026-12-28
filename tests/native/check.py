"""Validate native protocol records. A navigation URI alone never proves editor navigation."""
import argparse
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlparse


FIXTURE = Path(__file__).resolve().parents[2] / 'contracts/inputs/OI-002/editor/ProjectionTypes.kt'


def points_at_source(response, fragment):
    """A Kotlin definition must select source in the test project, not a mock URI.

    Inspect the known fixture rather than opening paths returned by a server. The
    fixture uses ASCII, so its Python and LSP UTF-16 positions coincide.
    """
    if not isinstance(response, list) or len(response) != 1:
        return False
    target = response[0]
    location = urlparse(target.get('targetUri') or target.get('uri') or '')
    if location.scheme != 'file' or not location.path.endswith('/OI-002/src/main/kotlin/ProjectionTypes.kt'):
        return False
    span = target.get('targetSelectionRange') or target.get('range')
    if not span or span['start']['line'] != span['end']['line']:
        return False
    lines = FIXTURE.read_text().splitlines()
    line = span['start']['line']
    if not 0 <= line < len(lines):
        return False
    selected = lines[line][span['start']['character']:span['end']['character']]
    return fragment in selected


def errors(report):
    return [item for item in report['items'] if item.get('severity') == 1]


def validate(data, control=False):
    failed = []

    def require(condition, description):
        if not condition:
            failed.append(description)

    def content(name):
        return (data.get(name) or {}).get('contents', {}).get('value', '')

    for name, result in data.items():
        require(not isinstance(result, dict) or 'protocolError' not in result, name + ' request failed')
    if control:
        require('KronosSelectResult_' not in content('row'), 'Control discovered a generated type')
        require(bool(errors(data['diagnostic'])), 'Control did not expose missing plugin errors')
        return failed

    row = re.search(r'val row: (KronosSelectResult_[0-9a-f]+)', content('row'))
    require(row and row.group(1) in content('use.hover'), 'Projection type at declaration and use')
    require(not errors(data['diagnostic']), 'Valid fixture has errors')
    for name, expected in [('uid', 'Int?'), ('name', 'String?')]:
        require(name in content(name + '.hover') and expected in content(name + '.hover'),
                f'Hover {name} must contain {expected}')
        require(points_at_source(data.get(name + '.definition'), name),
                f'{name} must navigate to its own source')
    # The generated class has a read-only Kotlin source of its own. Only the
    # member definitions point back to expressions in the original selection.
    definitions = data.get('use.typeDefinition') or []
    target = definitions[0] if isinstance(definitions, list) and len(definitions) == 1 else {}
    uri = urlparse(target.get('targetUri') or target.get('uri') or '')
    span = target.get('targetSelectionRange') or target.get('range') or {}
    require(row and uri.scheme == 'file' and uri.path.endswith(row.group(1) + '.kt')
            and span.get('start') != span.get('end'), 'Missing generated projection declaration')
    completion = data.get('completion') or []
    items = completion.get('items', []) if isinstance(completion, dict) else completion
    fields = {item['label'] for item in items}
    require({'uid', 'name'} <= fields and 'id' not in fields, 'Completion must expose only projected fields')
    for name, expected in [('uid', 'Int?'), ('name', 'String?')]:
        types = {item.get('labelDetails', {}).get('description') for item in items if item['label'] == name}
        require(types == {expected}, f'Completion must show {name} as {expected}')
    for key, token in [('missing', 'missing'), ('oldAlias', 'uid')]:
        require(any(e.get('code') == 'UNRESOLVED_REFERENCE' and token in e['message']
                    for e in errors(data[key])), f'Expected unresolved {token} after edit')
    for key in ('newAlias', 'undo'):
        require(not errors(data[key]), f'Unexpected errors in {key}')
    for case in ('OI-005', 'OI-032'):
        for suffix in ('', '.undo'):
            require([e.get('code') for e in errors(data.get(case + suffix, {'items': []}))]
                    == ['OPT_IN_USAGE_ERROR'], f'Missing opt-in diagnostic {case}{suffix}')
        require(case + '.fixed' in data and not errors(data[case + '.fixed']), f'Opt-in repair failed {case}')
    return failed


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('results', type=Path)
    parser.add_argument('--control', action='store_true')
    args = parser.parse_args()
    results = dict(map(json.loads, args.results.read_text().splitlines()))
    failures = validate(results, args.control)
    for failure in failures:
        print(failure, file=sys.stderr)
    sys.exit(bool(failures))
