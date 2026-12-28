"""Translate compiler facts into LSP results without guessing projection members."""

from collections import OrderedDict
import hashlib
from pathlib import Path
import re
from tempfile import TemporaryDirectory, gettempdir

from lsp_documents import Document, project_file


SELECTOR = re.compile(r"\s*\??\.(?P<gap>[ \t]*)(?P<name>`[^`\r\n]*`?|\w*)")
IDENTIFIER = re.compile(r"[^\W\d]\w*")
KEYWORDS = set("as break class continue do else false for fun if in interface is null object package return super this throw true try typealias typeof val var when while".split())


def diagnostics(document: Document, result: dict) -> list:
    """Preserve compiler ranges and severity, deduplicating repeated observations."""
    output = []
    seen = set()
    for entry in result["diagnostics"]:
        key = tuple(entry[k] for k in ("start", "end", "severity", "code", "message"))
        if key in seen or entry["severity"] not in (1, 2, 3, 4):
            continue
        seen.add(key)
        output.append({"source": "Kronos", "range": document.span(entry["start"], entry["end"]),
                       **{k: entry[k] for k in ("severity", "code", "message")}})
    return output


def identifier(name: str) -> str | None:
    if not IDENTIFIER.fullmatch(name):
        return None
    return f"`{name}`" if name in KEYWORDS else name


def declaration(receiver: dict):
    """Generate navigation text only. Never interpolate an expression or a file path."""
    name = receiver["type"].rstrip("?").split(".")[-1]
    if not identifier(name) or not name.startswith(("KronosSelectResult_", "KronosSelectContext_")):
        return None
    # ProjectionDeclarationBuilder binds each visible constructor parameter
    # to a public final mutable property. The observer omits private cascade keys.
    source = f"// Kronos projection (read-only)\npublic final class {name}(\n"
    offsets = {None: (source.index(name), len(name))}
    for member in receiver["members"]:
        key = member["name"]
        prop = identifier(key)
        kind = member["type"]
        if not prop or key in offsets or not re.fullmatch(r"[\w.?,<>* ()]+", kind):
            return None
        source += "    public final var "
        offsets[key] = (len(source), len(prop))
        source += f"{prop}: {kind},\n"
    return source + ")\n", offsets


class Views:
    """Bound generated Kotlin files to the current process and document generation."""

    def __init__(self, root: Path):
        self.root = root
        self.folder = None
        self.paths = OrderedDict()
        self.previous = None

    def clear(self, preserve_links=False):
        """Keep at most one detached generation for hover links across a module refresh.

        Detached files cannot be returned by location(). The next refresh, text
        edit, close or shutdown removes them even if no new link was requested.
        """
        if self.previous:
            self.previous.cleanup()
        self.previous = self.folder if preserve_links else None
        if self.folder and not preserve_links:
            self.folder.cleanup()
        self.folder = None
        self.paths.clear()

    def location(self, receiver: dict, member: dict | None):
        generated = declaration(receiver)
        if generated is None:
            return None
        text, offsets = generated
        if len(text) > 256_000:
            return None
        if not self.folder:
            base = Path(gettempdir()).resolve()
            if base.is_relative_to(self.root):
                return None
            self.folder = TemporaryDirectory(prefix="kronos-lsp-", dir=base)
        key = hashlib.sha256(text.encode()).hexdigest()
        path = Path(self.folder.name) / (key + ".kt")
        if key not in self.paths or not path.exists():
            with path.open("x", encoding="utf-8", newline="") as stream:
                stream.write(text)
            path.chmod(0o400)
            self.paths[key] = path
            if len(self.paths) > 64:
                _, oldest = self.paths.popitem(last=False)
                oldest.unlink(missing_ok=True)
        self.paths.move_to_end(key)
        start, length = offsets[member["name"] if member else None]
        doc = Document(text, 0)
        return {"uri": path.as_uri(), "range": doc.span(doc.units(start), doc.units(start + length))}


def source_location(member: dict, documents: dict, root: Path):
    """Trust only a local, readable declaration with a valid range in the target file."""
    uri = member.get("uri")
    path = project_file(root, uri)
    if path is None:
        return None
    try:
        target = documents.get(uri)
        if target is None:
            if path.stat().st_size > 16_000_000:
                return None
            target = Document(path.read_bytes().decode(), 0)
        start, end = member["start"], member["end"]
        # Synthetic FIR properties can inherit an alias, a select call or a
        # whole source expression as their anchor. None is a Kotlin declaration.
        lo, hi = target.index(start), target.index(end)
        token = re.escape(member["name"])
        prop = re.compile(r"\b(?:val|var)\s+(`?" + token + r"`?)(?!\w)")
        match = prop.match(target.text, lo)
        if not match:
            # Some observers return only the property token.
            if target.text[lo:hi].strip("`") != member["name"] or not re.search(
                    r"\b(?:val|var)\s+$", target.text[:lo]):
                return None
        else:
            lo, hi = match.span(1)
            if target.units(hi) > end:
                return None
        return {"uri": uri, "range": target.span(target.units(lo), target.units(hi))}
    except (OSError, ValueError, TypeError, KeyError):
        return None


def locate(doc: Document, result: dict, caret: int, completion: bool):
    """A projection only owns the receiver token and its immediate selector."""
    for receiver in result["receivers"]:
        start, end = doc.index(receiver["start"]), doc.index(receiver["end"])
        # FIR also reports entire call expressions. They own a following
        # selector but must not mask a more specific symbol inside a lambda.
        if not completion and start <= caret <= end and IDENTIFIER.fullmatch(doc.text, start, end):
            return receiver, None, start, end
        selector = SELECTOR.match(doc.text, end)
        if not selector:
            continue
        left, right = selector.span("name")
        if completion and selector.start("gap") <= caret < left:
            # In "it.| }" insert at the cursor without touching indentation
            # or the closing brace. Replace any existing selector to its right.
            return receiver, None, caret, caret if left == right else right
        if left <= caret <= right:
            if completion:
                return receiver, None, left, right
            for field in receiver["members"]:
                if field["name"] == selector["name"].strip("`"):
                    return receiver, field, left, right
    return None


def respond(method: str, result: dict, doc: Document, caret: int, views: Views, documents: dict):
    completion = method == "textDocument/completion"
    match = locate(doc, result, caret, completion)
    if not match:
        return {"isIncomplete": False, "items": []} if completion else None
    receiver, member, start, end = match
    bounds = doc.span(doc.units(start), doc.units(end))
    if completion:
        items = []
        seen = set()
        prefix = doc.text[start:caret].strip("`")
        for prop in receiver["members"]:
            name = prop["name"]
            label = identifier(name)
            if name not in seen and label and name.startswith(prefix):
                seen.add(name)
                items.append({"label": name, "kind": 10, "detail": prop["type"],
                              "textEdit": {"range": bounds, "newText": label}})
        return {"isIncomplete": False, "items": items}
    if method == "textDocument/typeDefinition" and not member:
        return views.location(receiver, None)
    if method in ("textDocument/definition", "textDocument/typeDefinition"):
        if member:
            location = source_location(member, documents, views.root)
            if location:
                return location
        return views.location(receiver, member)
    # Code spans keep compiler-provided text out of markdown link targets.
    kind = receiver["type"].replace("`", "")
    if member:
        summary = f"public final var {member['name']}: {member['type']}"
    else:
        summary = f"{doc.text[start:end]}: {kind}"
    content = "```kotlin\n" + summary.replace("`", "") + "\n```"
    target = views.location(receiver, None)
    if target:
        content += f"\n\n[`{kind}`]({target['uri']})"
        if not member:
            # Some editors display file links as plain text. Keep the actual
            # FIR member list visible on both the declaration and the usage.
            definition = declaration(receiver)
            if definition:
                code = definition[0].split("\n", 1)[1].rstrip()
                content += f"\n\n```kotlin\n{code}\n```"
    return {"contents": {"kind": "markdown", "value": content}, "range": bounds}
