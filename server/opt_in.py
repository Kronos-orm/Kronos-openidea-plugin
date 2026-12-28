"""Kronos opt-in actions use compiler scopes and leave native Kotlin actions intact."""
import re

from lsp_features import diagnostics

# The CLI emits the marker's custom message, without its ClassId. Unknown or
# changed messages must not cause an unrelated API to be opted into.
MARKERS = {
    ("OPT_IN_USAGE_ERROR", "Projection output names conflict. Kronos will assign deterministic _N suffixes "
     "or use the selected field in Context; explicit aliases are recommended."): "UnsafeProjectionOverride",
    ("OPT_IN_USAGE_ERROR", "This API is internal to Kronos and may change without notice."): "InternalKronosApi",
    ("OPT_IN_USAGE", "This function is cast, please use it carefully."): "UnsafeCondition",
}


def declaration_edit(doc, start, existing, marker):
    """Merge positional marker arguments or add an annotation at the FIR declaration."""
    literal = f"com.kotlinorm.annotations.{marker}::class"
    if existing:
        lo, hi = map(doc.index, existing)
        annotation = doc.text[lo:hi]
        # Preserve comments, named argument arrays and broken annotations verbatim.
        if not re.fullmatch(r"@[\w.]+\s*\(\s*(?:[\w.]+\s*::\s*class\s*,\s*)*(?:[\w.]+\s*::\s*class\s*)?\)", annotation):
            return None
        args = annotation[annotation.index("(") + 1:-1].rstrip()
        if re.search(rf"\b{marker}\s*::\s*class\b", args):
            return None
        prefix = "" if not args else " " if args.endswith(",") else ", "
        pos = existing[1] - 1
        return {"range": doc.span(pos, pos), "newText": prefix + literal}
    index = doc.index(start)
    indent = doc.text[doc.starts[doc.position(start)["line"]]:index]
    newline = "\r\n" if "\r\n" in doc.text else "\n"
    suffix = newline + indent if not indent.strip() else " "
    return {"range": doc.span(start, start), "newText": f"@kotlin.OptIn({literal})" + suffix}


def actions(uri, doc, result, params):
    """Return only fixes for current diagnostics intersecting the requested range."""
    only = params.get("context", {}).get("only")
    if not result or (only and "quickfix" not in only):
        return []
    left, right = (doc.caret(params["range"][k]) for k in ("start", "end"))
    selected = {}
    for item in diagnostics(doc, result):
        marker = MARKERS.get((item["code"], item["message"]))
        if not marker:
            continue
        start, end = (doc.caret(item["range"][k]) for k in ("start", "end"))
        if right < start or left > end:
            continue
        scopes = sorted(result.get("scopes", []), key=lambda scope: scope[1] - scope[0])
        for lo, hi, kind, name, existing in scopes:
            if not lo <= doc.units(start) <= doc.units(end) <= hi:
                continue
            edit = declaration_edit(doc, lo, existing, marker)
            if edit is None:
                continue
            title = f"Add @OptIn({marker}::class) to {kind} '{name}'"
            selected[lo, marker] = dict(title=title, kind="quickfix", diagnostics=[item], edit={
                "documentChanges": [{"textDocument": {"uri": uri, "version": doc.version}, "edits": [edit]}]})
    return list(selected.values())
