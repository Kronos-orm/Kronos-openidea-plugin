# Native Kotlin LSP acceptance

Use a clean Gradle wrapper directory, Kotlin LSP 271.6135.0 and the public Kronos snapshot repository. Python is used by the test client only.

```sh
python3 tests/native/project.py --wrapper "$WRAPPER" --output "$LAB/project"
python3 tests/native/probe.py "$SERVER" "$LAB/project" > "$LAB/results.jsonl"
python3 tests/native/check.py "$LAB/results.jsonl"
```

For the negative control create a second project with `--control` and pass the same flag to `check.py`. For additional modules use `--cases` with the corresponding IDs in [the manifest](../../contracts/manifest.json). The [matrix](matrix.py) records server responses. UI interactions require [desktop acceptance](../host/README.md).
