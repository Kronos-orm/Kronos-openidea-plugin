#!/usr/bin/env bash
# Compile only the observer with the caller's pinned compiler distribution.
set -euo pipefail
: "${KRONOS_COMPILER_CP:?Set the Kotlin 2.5.0 compiler classpath including stdlib}"
: "${KRONOS_OBSERVER_JAR:?Set an absolute path for the new observer JAR}"
output=$KRONOS_OBSERVER_JAR
if [[ $output != /*.jar || -e $output || -L $output ]]; then
  echo "KRONOS_OBSERVER_JAR must be a new absolute .jar path" >&2
  exit 2
fi
root=$(CDPATH='' cd -P "$(dirname "$0")/.." && pwd)
src=$root/observer/src/main
spi=META-INF/services/org.jetbrains.kotlin.compiler.plugin.CompilerPluginRegistrar
[[ -s "$src/resources/$spi" ]] || { echo "Missing observer provider: $spi" >&2; exit 2; }
java="${JAVA_HOME:+$JAVA_HOME/bin/}java"
jar="${JAVA_HOME:+$JAVA_HOME/bin/}jar"
compiler=org.jetbrains.kotlin.cli.jvm.K2JVMCompiler
version=$("$java" -cp "$KRONOS_COMPILER_CP" "$compiler" -version -no-stdlib -no-reflect 2>&1) || {
  printf '%s\n' "$version" >&2
  exit 1
}
if ! grep -Eq 'kotlinc-jvm 2\.5\.0([[:space:]]|$)' <<< "$version"; then
  echo "Expected Kotlin compiler 2.5.0, got $version" >&2
  exit 2
fi
mkdir -p "$(dirname "$output")"
tmp=$(mktemp -d "$(dirname "$output")/.kronos-observer.XXXXXXXX")
trap 'rm -rf "$tmp"' EXIT
"$java" -cp "$KRONOS_COMPILER_CP" "$compiler" -no-stdlib -no-reflect \
  -classpath "$KRONOS_COMPILER_CP" -jvm-target 17 -Xcontext-parameters \
  -module-name kronos_openidea_observer -d "$tmp/classes" "$src/kotlin"
"$jar" --create --file "$tmp/observer.jar" -C "$tmp/classes" . -C "$src/resources" .
# Publish only a complete archive. An existing destination is never overwritten.
ln "$tmp/observer.jar" "$output"
printf 'Observer built at %s\n' "$output"
