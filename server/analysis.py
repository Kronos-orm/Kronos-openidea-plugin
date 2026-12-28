# Copyright 2026 Kronos ORM contributors. Licensed under Apache-2.0.
"""Run the configured Kotlin compiler and FIR observer against a private source snapshot."""

from __future__ import annotations

import os
import re
import secrets
from compiler_worker import worker
import tempfile
import threading
from bisect import bisect_right
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import url2pathname

_MARKER = "__kronos_caret__"
_BUILD_FILES = ("build.gradle.kts", "build.gradle", "pom.xml", "module.yaml")
_UNREADABLE = {"build", "target", "out", "node_modules", "buildSrc", "generated", "vendor"}
_MAX_FILES = 1500
_MAX_BYTES = 16 * 1024 * 1024
_MAX_LOG = 16 * 1024 * 1024
_TIMEOUT = 60
_SELECTOR = re.compile(r"\.[ \t]*(`[^`\n]*|\w*)\Z")


def _units(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


class _Source:
    """Translate the compiler's LF-only UTF-16 offsets into the unedited document."""

    def __init__(self, uri: str, raw: str, caret: int | None):
        self.uri = uri
        self.bom = int(raw.startswith("\ufeff"))
        raw = raw[self.bom:]
        self.crlf = []
        offset = 0
        pos = 0
        for match in re.finditer(r"\r\n", raw):
            offset += _units(raw[pos:match.start()]) + 1
            self.crlf.append(offset)
            pos = match.end()
        text = raw.replace("\r\n", "\n").replace("\r", "\n")
        self.edit = None
        if caret is not None:
            if not self.bom <= caret <= len(raw) + self.bom:
                raise ValueError("Caret outside document")
            cursor = len(raw[:caret - self.bom].replace("\r\n", "\n"))
            # Replace the entire selector, including its untyped suffix on a mid-word edit.
            selector = _SELECTOR.search(text, text.rfind("\n", 0, cursor) + 1, cursor)
            if selector:
                left, right = selector.span(1)
                if selector[1].startswith("`"):
                    suffix = re.compile(r"[^`\n]*`").match(text, cursor)
                    if suffix:
                        right = suffix.end()
                else:
                    while right < len(text) and (text[right].isalnum() or text[right] == "_"):
                        right += 1
                start = _units(text[:left])
                self.edit = start, start + _units(text[left:right])
                text = text[:left] + _MARKER + text[right:]
        self.text = text
        self.size = _units(text)

    def original(self, index: int, end: bool = False) -> int:
        if not 0 <= index <= self.size:
            raise ValueError("FIR offset outside snapshot")
        if self.edit is not None:
            start, old_end = self.edit
            if index >= start + len(_MARKER):
                index += old_end - start - len(_MARKER)
            elif index > start:
                index = old_end if end else start
        return self.bom + index + bisect_right(self.crlf, index)

    def span(self, start: int, end: int) -> tuple[int, int]:
        if end < start:
            raise ValueError("Inverted FIR source range")
        return self.original(start), self.original(end, True)


def _file(uri: str, root: Path) -> Path:
    if not uri.isprintable():
        raise ValueError("Invalid file URI")
    parsed = urlsplit(uri)
    if (parsed.scheme != "file" or parsed.netloc not in ("", "localhost")
            or parsed.query or parsed.fragment):
        raise ValueError("Only local file URIs are allowed")
    path = Path(url2pathname(parsed.path))
    if not path.is_absolute() or not str(path).isprintable() or path.suffix != ".kt" or ".." in path.parts:
        raise ValueError("Only Kotlin source files are allowed")
    resolved = path.resolve()
    if not resolved.is_relative_to(root):
        raise ValueError("Source is outside the authorized module")
    relative = resolved.relative_to(root)
    if any(part.startswith(".") or part in _UNREADABLE for part in relative.parts):
        raise ValueError("Excluded source directory")
    if (path.is_symlink() or (path.exists() and not path.is_file())
            or (path.is_relative_to(root) and path != resolved)):
        raise ValueError("Source must be a regular file")
    return resolved


def _module(root: Path, source: Path) -> Path:
    """Honor build boundaries and separate standalone src trees without evaluating builds."""
    directory = source.parent
    while directory != root:
        if any((directory / name).is_file() for name in _BUILD_FILES):
            return directory
        if directory.name == "src":
            return directory.parent
        directory = directory.parent
    return root


def _source_dirs(module: Path, source: Path) -> list[Path]:
    """Keep sibling KMP targets and test fixtures out of main-source analysis."""
    parts = source.relative_to(module).parts
    if len(parts) < 3 or parts[0] != "src":
        return [module]
    name = parts[1]
    if name in ("main", "test") or name.endswith(("Main", "Test")):
        names = [name]
        if name == "test":
            names.append("main")
        if name.endswith("Test"):
            names.extend((name[:-4] + "Main", "commonTest"))
        if name.endswith(("Main", "Test")):
            names.append("commonMain")
        return [module / "src" / part for part in dict.fromkeys(names)]
    return [module / "src"]


def _read(path: Path, limit: int) -> bytes:
    if path.is_symlink() or not path.is_file():
        raise ValueError("Expected a regular file")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Compiler input or output exceeds the size limit")
    return data


def _permitted_files(module: Path, roots: list[Path], cancel: threading.Event | None):
    """Never descend into linked, generated or independently configured subprojects."""
    def fail(error: OSError):
        raise error

    remaining = 100_000
    for directory in roots:
        if not directory.is_dir() or directory.is_symlink() or directory.resolve() != directory:
            continue
        for current, children, files in os.walk(directory, onerror=fail, followlinks=False):
            _check_cancel(cancel)
            remaining -= len(children) + len(files)
            if remaining < 0:
                raise ValueError("Module tree too large. Select a narrower Kotlin project root")
            here = Path(current)
            if here != module and (any(name in files for name in _BUILD_FILES)
                                   or (directory == module and "src" in children)):
                children.clear()
                continue
            children[:] = sorted(
                n for n in children if not n.startswith(".") and n not in _UNREADABLE
                and not (here / n).is_symlink()
            )
            for name in sorted(files):
                candidate = here / name
                if (name.endswith(".kt") and not name.startswith(".")
                        and candidate.is_file() and not candidate.is_symlink()):
                    yield candidate


def _snapshot(root: Path, documents: dict[str, str], uri: str, caret: int | None,
              directory: Path, cancel: threading.Event | None) -> tuple[dict[Path, _Source], _Source]:
    """Overlay editor buffers on the authorized source set, keeping real files untouched."""
    target = _file(uri, root)
    module = _module(root, target)
    roots = _source_dirs(module, target)
    opened = {}
    for key, value in documents.items():
        if key == uri:
            continue
        try:
            path = _file(key, root)
        except ValueError:
            # Other workspace folders and scripts are never inputs to this compilation.
            continue
        if any(path.is_relative_to(d) for d in roots) and _module(root, path) == module:
            opened[path] = (key, value)
    if uri in documents:
        opened[target] = (uri, documents[uri])
    paths = {target, *opened}
    for path in _permitted_files(module, roots, cancel):
        _check_cancel(cancel)
        paths.add(path)
        if len(paths) > _MAX_FILES:
            raise ValueError("Too many Kotlin sources in the selected module")
    if len(paths) > _MAX_FILES:
        raise ValueError("Too many open Kotlin documents")

    budget = _MAX_BYTES
    files = {}
    for index, path in enumerate(sorted(paths)):
        _check_cancel(cancel)
        if path in opened:
            key, text = opened[path]
        else:
            key, text = path.as_uri(), _read(path, budget).decode("utf-8")
        budget -= len(text.encode("utf-8"))
        if budget < 0:
            raise ValueError("Kotlin module exceeds the source size limit")
        source = _Source(key, text, caret if path == target else None)
        # Preserve valid Kotlin file names while isolating duplicate basenames.
        name = path.name if not re.search(r"[\x00-\x1f:]", path.name) else "Source.kt"
        copy = directory / str(index) / name
        copy.parent.mkdir(parents=True)
        copy.write_bytes(source.text.encode("utf-8"))
        files[copy] = source
        if path == target:
            current = source
    return files, current


def _configured(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"Missing explicit {name} configuration")
    return value


def _absolute(name: str, value: str) -> Path:
    path = Path(value)
    if not path.is_absolute() or not value.isprintable():
        raise ValueError(f"{name} requires an absolute local path")
    return path.resolve(strict=True)


def _classpath(name: str) -> str:
    entries = []
    for item in _configured(name).split(os.pathsep):
        path = _absolute(name, item)
        if not (path.is_file() or path.is_dir()) or os.pathsep in str(path):
            raise ValueError(f"Invalid classpath entry in {name}")
        entries.append(str(path))
    return os.pathsep.join(entries)


def _plugin(name: str) -> str:
    path = _absolute(name, _configured(name))
    if not path.is_file() or path.suffix.lower() != ".jar" or "," in str(path) or os.pathsep in str(path):
        raise ValueError(f"{name} must name one compiler plugin JAR")
    return str(path)


def _check_cancel(cancel: threading.Event | None):
    if cancel is not None and cancel.is_set():
        raise RuntimeError("Kotlin analysis cancelled")


def _compile(work: Path, output: Path, hints: Path, root: Path,
             cancel: threading.Event | None) -> tuple[int, str]:
    """Use one CLI classloader for the two explicit plugins, never a project launcher."""
    home = os.environ.get("JAVA_HOME")
    executable = "java.exe" if os.name == "nt" else "java"
    java = _absolute("JAVA_HOME", home) / "bin" / executable if home else Path("/usr/bin/java")
    if not java.is_file():
        raise RuntimeError("Java not found. Configure JAVA_HOME for the compiler JDK")
    if java.resolve().is_relative_to(root):
        raise RuntimeError("The compiler JDK must be installed outside the workspace")
    # The JVM CLI enters IR on valid snapshots. Supply the required identity pair
    # only for this disposable output, independent of the project's real provider.
    provider = "OpenIdeaSnapshot_" + secrets.token_hex(16)
    option = "plugin:kronos-compiler-plugin:"
    plugins = (_plugin("KRONOS_PLUGIN_JAR"), _plugin("KRONOS_OBSERVER_JAR"))
    compiler_cp = os.pathsep.join((_classpath("KRONOS_COMPILER_CP"), *plugins))
    options = [
        "-no-stdlib", "-no-reflect",
        "-classpath", _classpath("KRONOS_PROJECT_CP"), "-jvm-target", "17",
        "-Xrender-internal-diagnostic-names", "-Xcollection-literals", "-Xcontext-parameters",
        "-Xcontext-sensitive-resolution", *(f"-Xplugin={path}" for path in plugins),
        "-P", f"{option}generated-provider-id={provider}",
        "-P", f"{option}generated-provider-fq-name=com.kotlinorm.generated.factory.{provider}",
        "-d", str(work / "out"), str(work / "src"),
    ]
    status = worker.compile(java, compiler_cp, work, options, lambda: _check_cancel(cancel), _TIMEOUT, _MAX_LOG)
    _check_cancel(cancel)
    return status, _read(work / "compiler.log", _MAX_LOG).decode("utf-8", errors="replace")


def _unescape(field: str) -> str:
    """Decode once, so a literal backslash followed by t does not become a tab."""
    escapes = {"\\": "\\", "r": "\r", "n": "\n", "t": "\t"}
    return re.sub(r"\\([\\rnt])", lambda match: escapes[match[1]], field)


def _records(output: Path, width: int, files: dict[Path, _Source], current: _Source):
    """Validate both observer streams against the exact same private source snapshot."""
    for line_number, line in enumerate(_read(output, _MAX_LOG).decode("utf-8").split("\n"), 1):
        if not line:
            continue
        fields = line.rstrip("\r").split("\t")
        if len(fields) != width:
            raise ValueError(f"Malformed FIR observation on line {line_number}")
        path, a, b, *payload = map(_unescape, fields)
        source = files.get(Path(path))
        if source is None:
            raise ValueError("Observer reported a source outside the snapshot")
        if source is not current:
            continue
        yield source.span(int(a), int(b)), payload


def _receivers(output: Path, files: dict[Path, _Source], current: _Source) -> list[dict]:
    groups = {}
    for (start, end), payload in _records(output, 9, files, current):
        kind, name, member_type, definition, left, right = payload
        members = groups.setdefault((start, end, kind), {})
        if not name:
            continue
        target = files.get(Path(definition)) if definition else None
        if definition and target is None:
            raise ValueError("Observer reported a definition outside the snapshot")
        lo, hi = target.span(int(left), int(right)) if target else (-1, -1)
        member = {"name": name, "type": member_type, "uri": target.uri if target else None,
                  "start": lo, "end": hi}
        if name not in members or target is not None:
            members[name] = member
    return [
        {"start": a, "end": b, "type": kind, "members": list(members.values())}
        for (a, b, kind), members in sorted(groups.items())
    ]


def _opt_in_scopes(work, files, current):
    """Keep declaration and annotation offsets in the client's original UTF-16 space."""
    path = work / "scopes.tsv"
    if not path.exists():
        return []
    scopes = []
    for (lo, hi), (kind, name, a, b) in _records(path, 7, files, current):
        existing = None if a == b == "-1" else current.span(int(a), int(b))
        if existing and not lo <= existing[0] < existing[1] <= hi:
            continue
        scopes.append((lo, hi, kind, name, existing))
    return scopes


def _add_ide_hints(diagnostics: list[dict], hints: Path, files: dict[Path, _Source], current: _Source):
    """Prefer the observer's exact FIR span when a CLI message points at the same token."""
    if not hints.exists():
        return
    positions = {(d["start"], d["code"]): i for i, d in enumerate(diagnostics)}
    for (start, end), (level, code, message) in _records(hints, 6, files, current):
        if level not in ("1", "2", "3", "4") or not code or not message:
            raise ValueError("Malformed FIR diagnostic")
        item = {"start": start, "end": end, "severity": int(level), "message": message, "code": code}
        key = start, code
        if key in positions:
            diagnostics[positions[key]] = item
        else:
            positions[key] = len(diagnostics)
            diagnostics.append(item)


_CODE = re.compile(r"^\[([A-Z][A-Z_0-9]*)]\s*(.*)", re.DOTALL)


def _diagnostics(work: Path, files: dict[Path, _Source], current: _Source):
    """Convert the compiler's one-based UTF-16 line/column pairs to original offsets."""
    diagnostics = []
    has_error = False
    rows = current.text.split("\n")
    starts = [0]
    for row in rows:
        starts.append(starts[-1] + _units(row) + 1)

    def offset(line: int, column: int) -> int:
        if not 1 <= line <= len(rows) or not 1 <= column <= starts[line] - starts[line - 1]:
            raise ValueError("Invalid Kotlin diagnostic location")
        return starts[line - 1] + column - 1

    for line in _read(work / "ranges.tsv", _MAX_LOG).decode("utf-8").split("\n"):
        if not line:
            continue
        path, row, col, end_row, end_col, level, detail = map(_unescape, line.split("\t"))
        if path.startswith("file:"):
            path = url2pathname(urlsplit(path).path)
        source = files.get(Path(os.path.normpath(work / path)))
        if source is None:
            continue
        severity = int(level)
        has_error |= severity == 1
        if source is not current:
            continue
        start = offset(int(row), int(col))
        if current.edit and current.edit[0] <= start < current.edit[0] + len(_MARKER):
            continue
        # A point-only diagnostic stays a point. Never infer a range from the source text.
        last_line, last_column = int(end_row), int(end_col)
        end = offset(last_line, last_column) if min(last_line, last_column) > 0 else start
        lo, hi = current.span(start, end)
        named = _CODE.match(detail)
        code, message = named.groups() if named else ("KOTLIN", detail)
        diagnostics.append({"start": lo, "end": hi, "severity": severity,
                            "message": message, "code": code})
    return diagnostics, has_error


def _uses_kronos(module: Path, files: dict[Path, _Source]) -> bool:
    """Build declarations are inert text only. Do not load workspace configuration."""
    if any("com.kotlinorm." in source.text for source in files.values()):
        return True
    for name in _BUILD_FILES:
        build = module / name
        if build.is_file() and not build.is_symlink():
            text = _read(build, 1024 * 1024)
            if b"kronos-core" in text or b"kronos-compiler-plugin" in text:
                return True
    return False


def analyze(root: Path, documents: dict[str, str], uri: str, caret: int | None,
            *, cancel: threading.Event | None = None) -> dict:
    """Compile one editor snapshot, returning only the requested document's FIR facts.

    Compilation errors with source positions are normal for partial edits. A bad
    compiler setup, missing observer, failed process or malformed TSV is a server
    error and must not replace the document's previous diagnostics with success.
    """
    _check_cancel(cancel)
    try:
        authorized = _absolute("KRONOS_PROJECT_ROOT", _configured("KRONOS_PROJECT_ROOT"))
        if not authorized.is_dir() or not root.is_absolute() or root.resolve(strict=True) != authorized:
            raise ValueError("Analysis root does not match KRONOS_PROJECT_ROOT")
        base = Path(tempfile.gettempdir()).resolve()
        if base.is_relative_to(authorized):
            raise ValueError("Compiler temp directory must be outside the workspace")
        with tempfile.TemporaryDirectory(prefix="kronos-fir-", dir=base) as folder:
            work = Path(folder)
            files, current = _snapshot(authorized, documents, uri, caret, work / "src", cancel)
            if not _uses_kronos(_module(authorized, _file(uri, authorized)), files):
                return {"receivers": [], "diagnostics": []}
            output = work / "observations.tsv"
            hints = work / "diagnostics.tsv"
            status, log = _compile(work, output, hints, authorized, cancel)
            diagnostics, has_error = _diagnostics(work, files, current)
            if status != 0 and not (status == 1 and has_error):
                # Avoid exposing arbitrary compiler logs or source excerpts in LSP errors.
                reason = next((line for line in log.splitlines()
                               if re.match(r"(?i)^(error|exception|fatal|e):", line)), "")
                raise RuntimeError(f"Kotlin compiler failed ({status}): {reason[:400]}")
            if not output.exists():
                raise RuntimeError("FIR observer produced no snapshot. Check compiler and plugin versions")
            _add_ide_hints(diagnostics, hints, files, current)
            return {"receivers": _receivers(output, files, current), "diagnostics": diagnostics,
                    "scopes": _opt_in_scopes(work, files, current) if any(
                        d["code"].startswith("OPT_IN_USAGE") for d in diagnostics) else []}
    except (OSError, ValueError) as error:
        raise RuntimeError(f"Kronos analysis failed: {error}") from error
