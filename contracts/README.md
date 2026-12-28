# Kotlin editor contract inputs

This directory contains source material for **49 editor contracts** from the Kronos JetBrains FIR + KEFS fixture. No host was run to create it. The manifest makes no compatibility or pass claim.

## Sync from source

Use Python 3.8 or newer from the plugin repository. The default source checkout is the adjacent `../Kronos-orm`. Both modes read the actual worktree, including uncommitted edits.

```sh
python3 scripts/sync_contracts.py --check
python3 scripts/sync_contracts.py --main ../Kronos-orm --write
```

The first command compares every managed file byte for byte. It fails for missing, stale, duplicate or unexpected inputs and for changes in either upstream source, including shared assertions. The second regenerates the manifest, reference fixture and editor buffers only. Review stale paths before removing any. Neither command launches an IDE, modifies the source checkout or creates test reports.

1. Keep the stable ID and method mapping in `ids.tsv` aligned with the source project's `tasklist/openidea-contracts.md`. The task board may be local, so a clean clone needs only the tracked Kotlin fixture and IDE script. Never renumber by source order. Append new IDs and document renamed or retired cases in review. A mismatch among fixture declarations, `ideRequiredTests` and the registry stops synchronization.
2. Review upstream method bodies and shared helpers, then adapt the extractor if their conventions change. Dedicated input expansions for binary dependencies, edits, previews, project closure, repeated projections and settings are pinned in `procedure-lock.json`. Review the expanded steps before changing a pinned hash. The script never rewrites this lock.
3. Regenerate and review the affected host adapters and expectations together. Changing the manifest, assertions, host version or loaded plugin invalidates affected runtime evidence. Never copy a prior run's outcome into these files.

## Consume one case at a time

`manifest.json` records relative source paths and SHA-256 digests. Each case maps its ID to the original method in `reference/KefsProjectionFixtureTest.kt` by inclusive, one-based lines. Hash the joined lines as UTF-8 with LF separators and no final newline. That method, its helpers and setup are authoritative. The structured assertions give the common helpers' arguments. A `hostProcedure` requires implementing the original method's full behavior, including any negative assertions.

Each input path is relative to this directory. Use `fileName` for the editor's project-relative name. Text has no artificial trailing newline. `caretOffsetUtf16` is a zero-based offset in UTF-16 code units after removing the fixture marker, or null when no marker was supplied. Preserve the fixture's indentation and isolate cases to avoid duplicate declarations. Never compile the entire input directory as one source set.

| IDs | Host action |
|---|---|
| OI-041 | Compile the dependency separately, attach the binary only, then open the consumer. |
| OI-042 | Edit the same live document, then request completion at the deleted property. |
| OI-044 | Apply edits in order, close and delete, probe old targets, recreate the original file. |
| OI-045 | Keep previews nonphysical and preserve navigation in the original project. |
| OI-046–047 | Trigger module and global invalidation or close an independent project while another remains active. |
| OI-048 | Analyze all ten declarations in one cold scope and observe update counts. |
| OI-049 | Perform a settings round trip with no Kotlin editor buffer. Zero buffers does not permit skipping this case. |

There are 63 buffers for 49 IDs. An execution report must be produced independently by a real host runner. Require the exact manifest digest, loaded artifact identity, compiler and host versions, one result per ID, reproducible evidence and complete assertion coverage. Reject missing, duplicated, disabled, skipped, failed or unimplemented cases. A successful sync cannot be substituted for this evidence.
