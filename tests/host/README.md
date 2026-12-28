# OpenIDEA 0.1.63 desktop acceptance on macOS

The suite starts **unverified**. Each stable ID in [the manifest](../../contracts/manifest.json) needs its own visible editor result and execution trace. Run the suite again when the manifest, installed component, Kotlin server, compiler or host changes. A successful LSP smoke or evidence check alone cannot establish desktop parity.

## What the host can automate

At upstream revision [71464ce](https://github.com/l0ng-ai/openidea/tree/71464ce92e6713074ac162894e904a314adae50c), the [IDE MCP server](https://github.com/l0ng-ai/openidea/blob/71464ce/docs/en/guide/mcp.mdx) exposes the real window through its stdio bridge. The probe opens one saved input, requests the current tab, and optionally requests Quick Documentation and fresh diagnostics. The tool list does not document basic completion, following documentation links or Go to Declaration. Use the [editor actions](https://github.com/l0ng-ai/openidea/blob/71464ce/docs/en/guide/code-intelligence.mdx) below. Go to Implementation has different semantics.

The [Playwright setup](https://github.com/l0ng-ai/openidea/blob/71464ce/playwright.config.ts) runs a web sample with in-memory backends. The [Rust language smoke](https://github.com/l0ng-ai/openidea/blob/71464ce/docs/en/contribute/testing/smoke.mdx) exercises its own fixtures. Neither verifies this installed contribution in a desktop window.

## Prepare an isolated run

1. Follow the [installation guide](../../README.md). Use a disposable, trusted Kotlin/JVM module with the matching Kronos dependencies, compiler plugin and language settings. Keep ordinary Kotlin support enabled. Record the macOS and JDK builds, both repository revisions, compiler classpath and module classpath digests, configured provider names and versions. Verify the host About panel, loaded plugin manifest, native Kotlin LSP build and actual JVM class origins. Preserve process approval, startup and provider logs with timestamps. If identity or provider attribution is unavailable, leave the result pending.
2. Run from the plugin checkout with Python 3.10+. Set `RUN` to a **new** private directory outside the project. Set `KOTLIN_COMPILER_JAR` to the compiler JAR actually used. Set KRONOS_PREFIX to the installed package directory and KRONOS_PLUGIN_JAR to the project compiler plugin JAR. Keep these shell variables for the final check.

```bash
python3 scripts/sync_contracts.py --check
artifacts=(--package "$KRONOS_PREFIX" --compiler "$KOTLIN_COMPILER_JAR"
           --plugin "$KRONOS_PLUGIN_JAR")
python3 tests/host/acceptance.py prepare "$RUN" "${artifacts[@]}"
```

3. Read each [scenario](../../contracts/ids.tsv) and the inclusive method lines and helper calls in [the fixture](../../contracts/reference/KefsProjectionFixtureTest.kt). Prepare prints role, source and 1-based UTF-16 position where marked. Use exactly the specified file name and bytes. Keep each ID in a fresh module or restore a clean module and restart between IDs. Never put the entire inputs tree on one classpath. Change the module root and restart with the correct environment if needed.

## Probe a saved input

Enable **Settings → Agents → MCP → IDE Server** only for this session if approved. Keep the loopback address, default token and normal approval prompts. In a separate Python environment install `mcp>=1.12,<2` and `jsonschema>=4,<5`. Set `PROJECT` to the prepared module. For example, put the OI-034 editor buffer at `src/main/kotlin/PropertyDocumentation.kt`, save it and open its project in the foreground. Use the executable from **Copy Stdio Config**.

```bash
python3 tests/host/desktop.py "$RUN" OI-034 editor "$PROJECT" \
  src/main/kotlin/PropertyDocumentation.kt --docs --diagnostics \
  --executable /Applications/OpenIDEA.app/Contents/MacOS/openidea
```

Use `--at LINE COLUMN` for an unmarked use site. Inspect the saved `OI-034/mcp-editor.json` for the visible tab, exact position, documentation content, provider health and complete per-file status. The host can clamp positions. A completed RPC sequence says nothing about assertion success. A missing tool or incompatible schema requires manual collection. Preserve failed probes separately. Never paste tokens into reports. Restore the original MCP setting afterward.

`check_files` syncs from disk and may trigger on-save processing. For unsaved changes, previews, first-open timing and lifecycle cases, perform the original sequence directly in the editor without preliminary probes. Capture the window and a correlated provider or instrumented host trace including document versions, ranges and response ordering. Keep private paths and unrelated projects out of shared evidence.

## Exercise the visible editor

| IDs | Required observation |
|---|---|
| 001–019 | Check the individual scenario, inferred nullable types, exclusions, overloads and errors. At empty selectors invoke Code → Code Completion → Basic (Control-Space), record the full list and check excluded names. In 003 inspect available intentions. In 005 isolate the FIR diagnostic without editor helpers and verify only the second id is marked. |
| 020–033 | Compare severity, message, count and the exact final occurrence range. Check valid queries for unexpected errors too. Inspect the editor and Problems with both providers active, including duplicate or stale diagnostics. |
| 034–040 | Hover and press F1, inspect the exact declaration and follow every relevant link. Press Command-B on the actual symbol, open the destination and check type, class and member declarations. Verify ordinary Kotlin still works. |
| 041 | Compile the dependency separately, attach only its binary, then open the consumer and check types, docs and navigation. |
| 042–044 | Edit the same document and inspect completion, old-name removal, type, docs and navigation. For 043 record the first cold analysis. For 044 preserve each edit, close, delete, probe and recreate in order. |
| 045–048 | Keep previews nonphysical. Record module and global invalidation separately, independent project closure and the surviving project. Capture scope identities, released targets and update counters. Ten cold projections permit at most one initialization update. A preview tab alone cannot prove nonphysical analysis. |
| 049 | Exercise both full settings round trips, normalization and project-relative persistence. Capture settings state before and after. No Kotlin buffer is required. |

For capabilities without equivalent UI or observability, record an unsupported or pending outcome. Never replace a lifecycle assertion with a fresh launch.

## Review evidence

Edit `$RUN/report.json`. Preserve `identity` and independently transcribe the observed `loaded` object with the same keys except `manifestSha256`. The package digest is the SHA-256 of the install receipt whose files the checker rehashes. Record an identified reviewer. Put a load evidence bundle in the run root and separate UI and trace bundles in each ID directory. Use objects like `{"file":"trace.zip","sha256":"…"}` for `loadEvidence`, `ui` and `trace`. Hash final redacted files with `shasum -a 256`. Record every input role's observation and the reviewer’s comparison against all fixture assertions in `review`. Mark `status` as `passed` only after review.

| Manifest kind | Fields in each result's actual object |
|---|---|
| assertCompletion | `labels` array of observed names |
| assertNoEditorErrors, assertEditorDiagnostic | `complete` boolean and `diagnostics` array of objects with `severity`, `message`, `start`, `end`. Use uppercase fixture severities and zero-based half-open UTF-16 document offsets. Retain all errors. |
| assertPropertyDocumentation | `definition` normalized visible text, `brokenLinks` array and `openedLink` target for rn |
| assertDeclarationNavigation | `opened` boolean, `property`, `type` from the opened declaration |
| hostProcedure | `steps` array with one entry per original assertion including negative checks. Each entry has `action`, `expected`, `observed` strings and a `passed` boolean. |

```bash
python3 scripts/sync_contracts.py --check
python3 tests/host/acceptance.py check "$RUN" "${artifacts[@]}"
```

The checker rejects missing or duplicate IDs, stale hashes, reused attachments, nonpassing status and inconsistent structured observations. It cannot authenticate screenshots, infer loaded classes from staged files or prove all procedural assertions were recorded. A reviewer must inspect the original artifacts, trace and method bodies before accepting a batch.
