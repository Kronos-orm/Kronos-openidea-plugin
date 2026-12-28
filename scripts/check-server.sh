#!/usr/bin/env bash
# Standalone compiler + stdio verification. This does not launch either editor.
# Supply absolute paths. The caller verifies the input hashes against the approved
# build and owns the observer output and the empty, disposable Kotlin module.
# KRONOS_MAIN_ROOT points to the upstream fixture + IDE script, not the test module.
# A fresh staging prefix is removed on exit, including when an assertion fails.
set -euo pipefail
umask 077
cd -P -- "$(dirname -- "$0")/.."
: "${JAVA_HOME:?Set the JDK 21 home}"
: "${KRONOS_COMPILER_CP:?Set the Kotlin 2.5.0 embeddable compiler classpath}"
: "${KRONOS_PLUGIN_JAR:?Set the production Kronos compiler plugin JAR}"
: "${KRONOS_OBSERVER_JAR:?Set a fresh absolute observer output path}"
: "${KRONOS_PROJECT_CP:?Set the Kotlin module analysis classpath}"
: "${KRONOS_PROJECT_ROOT:?Set an empty temporary Kotlin module directory}"
main=${KRONOS_MAIN_ROOT:-"$PWD/../Kronos-orm"}

# Compare all fixture sources, assertions, stable IDs and input bytes before compilation.
unset KRONOS_KOTLIN_LSP
python3 -I -B scripts/sync_contracts.py --main "$main" --check
python3 -I -B tests/test_kotlin_session.py
python3 -I -B - <<'PY'
import hashlib
import os
from pathlib import Path
import re
from zipfile import ZipFile


def require(ok, message):
    if not ok:
        raise SystemExit(message)


def jar_paths(key):
    """Keep class resolution deterministic. No cwd entries, wildcards or duplicate inputs."""
    paths = [Path(item) for item in os.environ[key].split(os.pathsep)]
    require(all(p.is_absolute() and p.is_file() and p.suffix == '.jar' for p in paths),
            f'{key} requires absolute JAR paths')
    require(len({p.resolve() for p in paths}) == len(paths), f'Duplicate JAR in {key}')
    return paths


def inventory(role, paths, markers):
    """Record actual bytes in loader order and reject missing or shadowed classes."""
    counts = dict.fromkeys(markers, 0)
    for index, path in enumerate(paths):
        digest = hashlib.sha256()
        with path.open('rb') as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b''):
                digest.update(chunk)
        with ZipFile(path) as jar:
            for entry in jar.namelist():
                if entry in counts:
                    counts[entry] += 1
        print(f'{role}[{index}] sha256={digest.hexdigest()}')
    for marker, count in counts.items():
        require(count == 1, f'{role} expected one {marker}, found {count}')


home = Path(os.environ['JAVA_HOME'])
require(home.is_absolute() and all(os.access(home / 'bin' / name, os.X_OK) for name in ('java', 'jar')),
        'JAVA_HOME requires a JDK')
require(re.search(r'^JAVA_VERSION="21[."]', (home / 'release').read_text(), re.M), 'Expected JDK 21')
module = Path(os.environ['KRONOS_PROJECT_ROOT'])
require(module.is_absolute() and module.is_dir() and not module.is_symlink() and not any(module.iterdir()),
        'KRONOS_PROJECT_ROOT must be an empty temporary directory')
observer = Path(os.environ['KRONOS_OBSERVER_JAR'])
require(observer.is_absolute() and observer.suffix == '.jar' and not os.path.lexists(observer)
        and module.resolve() not in observer.resolve().parents, 'Use a new observer path outside the module')

compiler = jar_paths('KRONOS_COMPILER_CP')
project = jar_paths('KRONOS_PROJECT_CP')
plugin = jar_paths('KRONOS_PLUGIN_JAR')
require(len(plugin) == 1 and plugin[0].resolve() not in {p.resolve() for p in compiler + project},
        'Supply one compiler plugin separately from both classpaths')
inventory('compiler', compiler, ('org/jetbrains/kotlin/cli/jvm/K2JVMCompiler.class',
                                 'org/jetbrains/kotlin/com/intellij/openapi/project/Project.class'))
inventory('project', project, ('kotlin/Unit.class', 'com/kotlinorm/Kronos.class',
                               'com/kotlinorm/syntax/SqlIdentifier.class'))
registrar = 'com.kotlinorm.compiler.plugin.KronosCompilerPluginRegistrar'
inventory('plugin', plugin, (registrar.replace('.', '/') + '.class',))
with ZipFile(plugin[0]) as jar:
    providers = jar.read('META-INF/services/org.jetbrains.kotlin.compiler.plugin.CompilerPluginRegistrar')
    require(registrar in providers.decode().splitlines(), 'Missing production plugin registrar')
print('contracts sha256=' + hashlib.sha256(Path('contracts/manifest.json').read_bytes()).hexdigest())
PY

# build-observer checks the compiler's reported version and refuses stale outputs.
bash scripts/build-observer.sh
if command -v sha256sum >/dev/null; then
    sha256sum -- "$KRONOS_OBSERVER_JAR"
else
    shasum -a 256 "$KRONOS_OBSERVER_JAR"
fi

# Test the packaged launcher, not an import of the development source tree.
scratch=$(mktemp -d "${TMPDIR:-/tmp}/kronos-check.XXXXXXXX")
prefix=$scratch/install
supervisor=
cleanup() {
    local status=$?
    trap - EXIT
    trap '' INT TERM HUP
    if [[ -n $supervisor ]]; then
        kill -TERM "$supervisor" 2>/dev/null || true
        wait "$supervisor" || true
    fi
    if [[ -e $prefix ]]; then
        python3 -I -B scripts/install.py uninstall --prefix "$prefix" || status=1
        [[ ! -e $prefix && ! -L $prefix ]] || status=1
    fi
    rm -rf -- "${scratch:?}" || status=1
    exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT TERM HUP
python3 -I -B scripts/install.py install --prefix "$prefix"
export KRONOS_LSP_BIN="$prefix/bin/kronos-openidea"
[[ -x $KRONOS_LSP_BIN ]]
cmp plugin.toml "$prefix/plugin/plugin.toml"

# Give every suite its own empty module and temporary tree. Each subprocess owns
# its LSP and compiler process group, even if its assertion fails before shutdown.
python3 -I -S -B -u - "$scratch" <<'PY' &
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time

suites = {
    'lsp_smoke': ['--timeout', '120'],
    'lsp_matrix': ['--timeout', '120'],
    'lsp_navigation': ['--timeout', '120'],
    'lsp_binary': ['--timeout', '120'],
    'lsp_lifecycle': ['--timeout', '180'],
    'lsp_opt_in': [],
    'shared_settings': [],
}
scratch = Path(sys.argv[1]).resolve()
running = {}
results = {}
cancelled = False


def cancel(signum, frame):
    """Defer cleanup until the current child is registered."""
    global cancelled
    cancelled = True


def stop_group(process):
    """A dead suite may still have a live compiler holding files in its module."""
    try:
        os.killpg(process.pid, signal.SIGTERM)
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            pass
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    process.wait()


def supervise(root):
    """Report failures as suites exit. A failed assertion must not hide other results."""
    for name, args in suites.items():
        if cancelled:
            return
        module = root / name
        tmp = scratch / name
        module.mkdir()
        tmp.mkdir()
        env = dict(os.environ, KRONOS_PROJECT_ROOT=str(module), TMPDIR=str(tmp))
        with (scratch / (name + '.log')).open('xb') as log:
            command = [sys.executable, '-I', '-S', '-B', '-u', f'tests/{name}.py', *args]
            running[name] = subprocess.Popen(command, env=env, stdin=subprocess.DEVNULL,
                                             stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        print(f'{name}: started')

    while running and not cancelled:
        for name, process in list(running.items()):
            status = process.poll()
            if status is None:
                continue
            stop_group(process)
            del running[name]
            results[name] = status
            print(f'{name}: exit={status}')
            print((scratch / (name + '.log')).read_text(errors='replace'), end='')
        if running:
            time.sleep(0.25)


for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
    signal.signal(sig, cancel)
with tempfile.TemporaryDirectory(dir=os.environ['KRONOS_PROJECT_ROOT']) as workspace:
    try:
        supervise(Path(workspace))
    finally:
        for child in running.values():
            stop_group(child)
        print('Standalone suite exits:', ' '.join(f'{name}={results.get(name, "incomplete")}' for name in suites))
if cancelled or any(results.get(name) != 0 for name in suites):
    raise SystemExit(1)
PY
supervisor=$!
status=0
wait "$supervisor" || status=$?
supervisor=
if (( status != 0 )); then exit "$status"; fi
python3 -I -B scripts/install.py uninstall --prefix "$prefix"
[[ ! -e $prefix && ! -L $prefix ]]
echo 'Standalone LSP, settings and package checks passed. OpenIDEA and JetBrains host tests were not run.'
