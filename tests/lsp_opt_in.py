"""Apply the returned quick fixes and let Kotlin verify both source revisions."""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lsp_smoke import index, opened, require, run


async def change(doc, text):
    doc.version += 1
    doc.text = text
    await doc.client.send("textDocument/didChange", {
        "textDocument": {"uri": doc.uri, "version": doc.version},
        "contentChanges": [{"text": text}]})


async def opt_in(client, inputs, workspace):
    """Check both duplicate labels and a shadowed ORDER BY field."""
    for key in ("OI-005", "OI-032"):
        async with opened(client, inputs, key, workspace) as doc:
            for merge in (False, True):
                if merge:
                    await change(doc, original.replace("fun ", "@OptIn(kotlin.ExperimentalStdlibApi::class)\nfun ", 1))
                else:
                    original = doc.text
                items = await client.diagnostics(doc.uri, doc.version)
                target = next(d for d in items if d.get("code") == "OPT_IN_USAGE_ERROR")
                params = dict(textDocument=dict(uri=doc.uri), range=target["range"],
                              context=dict(diagnostics=[target], only=["quickfix"]))
                actions = await client.request("textDocument/codeAction", params)
                require(len(actions) == 1 and "UnsafeProjectionOverride" in actions[0]["title"],
                        f"{key} unexpected actions {actions}")
                patch = actions[0]["edit"]["documentChanges"][0]
                require(patch["textDocument"] == {"uri": doc.uri, "version": doc.version}, "Stale edit")
                edit = patch["edits"][0]
                start = index(doc.text, edit["range"]["start"])
                end = index(doc.text, edit["range"]["end"])
                text = doc.text[:start] + edit["newText"] + doc.text[end:]
                require(text.count("OptIn(") == 1, "Repeated annotation")
                await change(doc, text)
                await doc.clean()
                require(not await client.request("textDocument/codeAction", params), "Stale action")
                print(key, "merged" if merge else "added", "and rechecked")


if __name__ == "__main__":
    asyncio.run(run(150, opt_in))
