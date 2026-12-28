"""Document coordinates and the filesystem boundary shared by LSP requests."""

from bisect import bisect_left, bisect_right
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit
from urllib.request import url2pathname


def local_path(uri: str) -> Path:
    """Reject remote authorities and ambiguous URIs before resolving symlinks."""
    if not isinstance(uri, str) or not uri.isprintable():
        raise ValueError("invalid file URI")
    parts = urlsplit(uri)
    if parts.scheme != "file" or parts.netloc not in ("", "localhost") or parts.query or parts.fragment:
        raise ValueError("expected a local file URI")
    if not unquote(parts.path, errors="strict").isprintable():
        raise ValueError("invalid path")
    path = Path(url2pathname(parts.path))
    if not path.is_absolute() or ".." in path.parts or path.is_symlink():
        raise ValueError("expected an absolute path")
    return path.resolve()


def project_file(root: Path, uri: str) -> Path | None:
    """Unsaved Kotlin files are allowed. Never include build output or generated views."""
    try:
        path = local_path(uri)
        relative = path.relative_to(root)
        if path.suffix != ".kt" or any(p.startswith(".") or p in {"build", "target", "out", "node_modules", "buildSrc", "generated", "vendor"} for p in relative.parts):
            return None
        return path if not path.exists() or path.is_file() else None
    except (ValueError, OSError, RuntimeError):
        return None


def number(value: int) -> int:
    if type(value) is not int:
        raise ValueError("expected an integer")
    return value


class Document:
    """Index newlines and astral characters once, retaining the exact original CR/LF bytes."""

    def __init__(self, text: str, version: int):
        if not isinstance(text, str) or re.search(r"[\ud800-\udfff]", text):
            raise ValueError("invalid document text")
        self.text = text
        self.version = number(version)
        self.starts = [0]
        self.ends = []
        for match in re.finditer(r"\r\n|\r|\n", text):
            self.ends.append(match.start())
            self.starts.append(match.end())
        self.ends.append(len(text))
        self.astral = [m.start() for m in re.finditer(r"[\U00010000-\U0010ffff]", text)]
        self.wide = [i + index for index, i in enumerate(self.astral)]

    def units(self, index: int) -> int:
        """Convert a Python offset to a compiler offset."""
        return index + bisect_left(self.astral, index)

    def index(self, units: int) -> int:
        """Offsets between the two surrogate halves have no equivalent Python index."""
        index = number(units) - bisect_left(self.wide, units)
        if not 0 <= index <= len(self.text) or self.units(index) != units:
            raise ValueError("invalid UTF-16 offset")
        return index

    def caret(self, position: dict) -> int:
        line, column = number(position["line"]), number(position["character"])
        if not 0 <= line < len(self.starts) or column < 0:
            raise ValueError("invalid position")
        return self.index(min(self.units(self.starts[line]) + column, self.units(self.ends[line])))

    def position(self, offset: int) -> dict:
        index = self.index(offset)
        line = bisect_right(self.starts, index) - 1
        return {"line": line, "character": self.units(min(index, self.ends[line])) - self.units(self.starts[line])}

    def span(self, start: int, end: int) -> dict:
        if number(start) > number(end):
            raise ValueError("reversed range")
        return {"start": self.position(start), "end": self.position(end)}

    def change(self, version: int, changes: list) -> "Document":
        """Apply an entire update atomically. Each range uses the preceding change's text."""
        if not isinstance(changes, list) or not changes:
            raise ValueError("expected document changes")
        current = self
        for change in changes:
            text = change["text"]
            if "range" in change:
                bounds = change["range"]
                start, end = current.caret(bounds["start"]), current.caret(bounds["end"])
                if start > end:
                    raise ValueError("reversed edit")
                text = current.text[:start] + text + current.text[end:]
            current = Document(text, version)
        return current
