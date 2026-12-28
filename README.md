# Kronos ORM for OpenIDEA

[Download 0.5.0 for Windows x64, macOS and Linux](https://github.com/Kronos-orm/Kronos-openidea-plugin/releases/download/0.5.0/kronos-openidea-0.5.0.zip) — [Installation instructions / 中文安装说明](INSTALL.md)

Install and enable [Kotlin Toolchain 0.1.13](https://github.com/springeye/kotlin-toolchain/releases/tag/v0.1.13) (`springeye.kotlin-toolchain`) in OpenIDEA 0.1.63 or later. Kronos requires this exact plugin version. A missing, disabled or different version blocks activation. The Kotlin compiler version for your module is **2.5.0**.

Run `setup.py` once from the release ZIP and approve the bundled launcher for your module in **Settings → Plugins**. OpenIDEA starts it when you open a Kotlin file. You can launch the IDE normally on subsequent visits. The source build below is for contributors.

The plugin uses a native language-server contribution and a separate Kotlin FIR observer. The [contract inputs](contracts/README.md) describe the expected JetBrains FIR + KEFS behavior. Compiling the observer, checking those inputs or exchanging LSP messages alone cannot establish editor parity.

OpenIDEA has opened and checked 48 sample files across several local runs. A file check alone does not verify every interaction. The settings case has standalone coverage. See the [native FIR integration design](docs/openidea-native-fir.zh-CN.md) for the host compatibility experiment and remaining acceptance criteria.

## Host and architecture

Target host **OpenIDEA 0.1.63** on Windows x64, macOS and Linux, with plugin API **1.26** or a compatible newer 1.x version. The following references point to the [release source](https://github.com/l0ng-ai/openidea/tree/7e204e15aed6c2305d36e565c8133a2b03639484).

- The [Kotlin definition](https://github.com/l0ng-ai/openidea/blob/7e204e15aed6c2305d36e565c8133a2b03639484/languages/kotlin.toml#L1-L39) recognizes `.kt` and `.kts`. It prefers JetBrains `kotlin-lsp`, with fwcd and kmp-lsp as alternatives. The Kronos adapter targets Kotlin/JVM module sources. Script evaluation and automatic build import are outside its scope.
- [Language server contributions](https://github.com/l0ng-ai/openidea/blob/7e204e15aed6c2305d36e565c8133a2b03639484/docs/en/plugins/guides/language-features.mdx#L376-L400) let a data-only `plugin.toml` append an additional server. The host derives an optional permission to start `kronos-openidea --stdio`. Refusing `process:kronos-openidea` leaves the contribution inactive. The external process runs as your user and can execute Java, including the specified compiler plugins. Grant access only to an executable and artifacts you trust.
- The host gives its own server precedence on name collisions. This plugin has a distinct name. It cannot inject KEFS into an existing Kotlin server or remove that server's diagnostics. The [host's Kotlin selection](https://github.com/l0ng-ai/openidea/blob/7e204e15aed6c2305d36e565c8133a2b03639484/docs/en/languages/java.mdx#L13-L17) can be project specific. Check which servers actually start. Verify completion, navigation, hover and overlapping diagnostics in the editor before relying on the combination.
- The first installed JetBrains Kotlin LSP distribution inspected for this target was 271.4960.0. Its Kotlin analysis API JAR reported compiler version `2.5.20-dev-6958`. The separate observer uses a matched **Kotlin 2.5.0** compiler and Kronos plugin. It does not load into that LSP process.

## Projection opt-in actions

On a duplicate projected label or a shadowed ORDER BY property, prefer an explicit alias. If the overlap is intentional, request context actions on the reported token (Option+Enter on macOS). The server offers an explicit opt-in for an enclosing named function or class and preserves other Kotlin actions. It extends ordinary positional opt-in lists. It leaves complex annotations untouched. Protocol tests cover OI-005 and OI-032. The interactive menu still needs host verification.

## Build from source on macOS or Linux

Use JDK 21 with `java` and `jar`, Bash, and Python 3.10 or newer. Run the following from this checkout, replacing the paths with existing trusted files. Classpaths are colon-separated absolute paths on macOS. Supply the full compiler runtime dependency set, including the standard library. The module classpath must match the project, including its compiled dependencies. Expand classpaths explicitly and keep the observer output outside the installation prefix.

```sh
export JAVA_HOME="/absolute/path/to/jdk"
export KRONOS_PROJECT_ROOT="/absolute/path/to/trusted-module"
export KRONOS_COMPILER_CP="/absolute/path/to/kotlin-compiler-embeddable-2.5.0.jar:/absolute/path/to/kotlin-stdlib-2.5.0.jar:/absolute/path/to/other-compiler-dependencies.jar"
export KRONOS_PLUGIN_JAR="/absolute/path/to/kronos-compiler-plugin.jar"
export KRONOS_PROJECT_CP="/absolute/path/to/kotlin-stdlib-2.5.0.jar:/absolute/path/to/kronos-core-jvm.jar:/absolute/path/to/kronos-syntax-jvm.jar"
export KRONOS_OBSERVER_JAR="$HOME/kronos-tools/observer.jar"
bash scripts/build-observer.sh
```

The build checks the compiler version, compiles `observer/src/main/kotlin` with context parameters and includes the registrar in `META-INF/services`. Choose a new output file for each build. The script refuses to replace an existing JAR. Neither this build nor the installer invokes the target project's Gradle wrapper, Maven, or project scripts.

## Install a source build on macOS or Linux

1. Choose an unused directory with an existing parent. Keep it outside the workspace. The installer copies the launcher, server Python sources, manifest and license and writes a file inventory. It leaves the IDE settings, plugin registry, grants and shell profiles untouched.

   ```sh
   export KRONOS_PREFIX="$HOME/kronos-openidea-0.5.0"
   python3 -I -S scripts/install.py install --prefix "$KRONOS_PREFIX"
   export PATH="$KRONOS_PREFIX/bin:$PATH"
   ```

2. Fully quit OpenIDEA. Start it with the configured environment and a trusted PATH that includes the installed launcher and Python 3.10+. A running GUI instance may retain an earlier environment. For a local macOS installation, launch from the configured terminal with `/Applications/OpenIDEA.app/Contents/MacOS/openidea`. Keep these variables scoped to your intended session.
3. Under **Settings → Plugins**, use **Install Plugin from Package File…** and select `$KRONOS_PREFIX/plugin/plugin.toml`. Review the unsigned local package and authorize only the expected launcher path. The [packaging guide](https://github.com/l0ng-ai/openidea/blob/7e204e15aed6c2305d36e565c8133a2b03639484/docs/en/plugins/publishing/packaging.mdx) describes installation from disk.
4. Open the configured module. Under **Settings → Languages & Frameworks → Language Servers**, check the Kotlin selection and the `kronos-openidea` status. Use one of the two launch modes below.
5. If the server fails to start, choose the absolute launcher under **Settings → Plugins → Kronos ORM for Kotlin → Permissions** for this project, then check process approval, executable resolution and the five `KRONOS_*` inputs in the IDE process. The launcher refuses missing inputs. It communicates over standard input and output. Never paste compiler logs into its protocol stream. After changing module or classpath, restart with that module's environment.

## Kotlin language service

For projection support and ordinary Kotlin features together, set `KRONOS_KOTLIN_LSP` in the trusted launcher to the absolute path of the IDE-managed JetBrains `kotlin-lsp` executable outside the project. In **Settings → Languages & Frameworks → Language Servers → This project → Kotlin**, select **None** in the exclusive Kotlin group and leave **kronos-openidea** enabled. This avoids running two independent copies. The IDE should report **Kronos + Kotlin** during initialization. Leave global settings alone. Before uninstalling, restore the Kotlin group to **Auto** in that project.

The launcher starts the selected JetBrains server with `--stdio`. It handles project import and ordinary Kotlin editing. Kronos answers projection-aware requests with FIR facts and checks member diagnostics against that same document revision. Unknown members remain errors. The compiler worker reuses its JVM within one editor session. Each snapshot has fresh compiler options, registered plugins and isolated temporary output.

Without `KRONOS_KOTLIN_LSP`, Kronos runs as an additional server. Keep the regular Kotlin service enabled in this mode. An independent Kotlin server may report an unresolved projection because it lacks Kronos FIR information. Confirm that a window projection provides `rn: Int?` and that a nonexistent member stays unresolved.

The packaged icon uses the paths and colors from [Kronos ORM](https://github.com/Kronos-orm/Kronos-orm/blob/d36deb6f0ea6163c6bab437f3007cc83c50fe05a/assets/kronos-circle.svg), simplified to fit OpenIDEA's 16 KiB SVG limit.

## Disable, update or remove

Disable or uninstall the contribution in **Settings → Plugins** first, then quit OpenIDEA. Remove the staged files from the source checkout with the same prefix.

```sh
python3 -I -S scripts/install.py uninstall --prefix "$KRONOS_PREFIX"
```

Uninstall checks the recorded paths and hashes before deleting any files. It refuses unexpected files, links and modifications. Inspect such differences manually. The separately built observer and supplied dependencies remain under your control. Use a new prefix and observer path for an update, recheck the executable grant and restore the previous session environment when done.

## Verification status

For a standalone check on a Linux verification machine, set the same compiler and dependency variables, use an **empty temporary module** for `KRONOS_PROJECT_ROOT`, choose a **fresh** observer output, and set `KRONOS_MAIN_ROOT` to the Kronos ORM source checkout. Run `bash scripts/check-server.sh`. It checks the supplied JARs and contracts, builds the observer, stages files in a temporary prefix, and exercises the installed launcher over stdio. This does not open an editor.

Installation and the project-scoped executable grant were exercised on OpenIDEA 0.1.62. Protocol checks alone do not establish desktop parity. For each [contract](contracts/manifest.json), collect the exact host version, plugin and compiler identities, request and response positions, editor-visible results and any invalidation steps. Keep negative and positive assertions synchronized with the source fixture. A target-specific limitation must remain visible in the report until reproduced and resolved.
