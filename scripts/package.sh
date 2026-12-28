#!/usr/bin/env bash
# Stage from a clean checkout. Ship the exact observer exercised by the stdio suites.
set -euo pipefail
cd -P -- "$(dirname -- "$0")/.."
version=$(python3 -I -c 'import tomllib; print(tomllib.load(open("plugin.toml", "rb"))["version"])')
name=kronos-openidea-$version
package=kronos-orm.kotlin-$version.oiplugin
dist=$PWD/dist
mkdir "$dist"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
root=$work/$name
python3 -I -B scripts/install.py install --prefix "$root"
cp scripts/setup.py scripts/runtime.lock INSTALL.md "$root/"
mkdir "$work/module"
python3 -I "$root/setup.py" "$work/module"
source "$root/env.sh"
bash scripts/check-server.sh
(
    cd "$root/plugin"
    zip -qX "$root/$package" plugin.toml LICENSE icon.svg description.md description.zh-CN.md
)
(
    cd "$work"
    zip -qX "$dist/$name.zip" "$name"/{INSTALL.md,setup.py,runtime.lock,observer.jar,bin/kronos-openidea,server/*.py,plugin/*,"$package"}
)
# Exercise the extracted bundle including its executable bit, environment and JAR.
mkdir "$work/extracted"
cd "$work/extracted"
unzip -q "$dist/$name.zip"
cd "$name"
for file in plugin/*; do unzip -p "$package" "${file#plugin/}" | cmp - "$file"; done
cp -R "$root/lib" .
python3 -I setup.py "$work/module"
source ./env.sh
export KRONOS_LSP_BIN="$PWD/bin/kronos-openidea"
test -x "$KRONOS_LSP_BIN"
cd "$dist/.."
python3 -I -B tests/lsp_smoke.py --timeout 120
cd "$dist"
sha256sum "$name.zip" > SHA256SUMS
