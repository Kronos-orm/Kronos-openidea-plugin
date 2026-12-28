"""Collect a single desktop MCP probe. This does not change any verdict."""
import argparse
import asyncio
import json
from pathlib import Path

from jsonschema import validate
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from acceptance import MANIFEST, cases, digest, inside, position, read, require


def arguments(schema, path, point, tool):
    """Use only advertised fields. Unknown schemas require explicit adaptation."""
    properties = schema["properties"]
    if tool == "get_current_file":
        values = {}
    elif tool == "check_files":
        fields = [name for name in ("filePaths", "paths", "files")
                  if name in properties and properties[name].get("type") == "array"]
        require(len(fields) == 1, str(schema))
        values = {fields[0]: [path]}
        if "errorsOnly" in properties:
            values["errorsOnly"] = False
    else:
        values = {"filePath": path, **(point or {})}
        if tool == "open_file_in_editor" and "focus" in properties:
            values["focus"] = True
    require(values.keys() <= properties.keys(), str(schema))
    validate(values, schema)
    return values


async def collect(session, args, log):
    """Keep the raw reply so reviewers can detect partial diagnostics or wrong tabs."""
    init = await session.initialize()
    log["bridge"] = init.serverInfo.model_dump(mode="json")
    tools = {}
    cursor = None
    while True:
        page = await session.list_tools(cursor=cursor)
        tools.update({tool.name: tool.inputSchema for tool in page.tools})
        cursor = page.nextCursor
        if not cursor:
            break
    requests = ["open_file_in_editor", "get_current_file"]
    if args.docs:
        requests.append("get_symbol_info")
    if args.diagnostics:
        requests.append("check_files")
    for tool in requests:
        require(tool in tools, "Missing tool " + tool)
        fields = arguments(tools[tool], args.file, log["point"], tool)
        reply = await session.call_tool(tool, arguments=fields)
        log["calls"].append({"name": tool, "arguments": fields,
                             "reply": reply.model_dump(mode="json", by_alias=True)})
        require(not reply.isError, "MCP error " + tool)


async def probe(args, log):
    bridge = StdioServerParameters(command=str(args.executable.resolve(strict=True)),
                                   args=["--mcp-stdio", "--project", str(args.project.resolve())])
    async with stdio_client(bridge) as streams:
        async with ClientSession(*streams) as session:
            await collect(session, args, log)


def main():
    """Bind the selected saved fixture to a prepared run before contacting the IDE."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("case")
    parser.add_argument("role")
    parser.add_argument("project", type=Path)
    parser.add_argument("file", help="Project-relative saved fixture")
    parser.add_argument("--executable", required=True, type=Path)
    parser.add_argument("--docs", action="store_true")
    parser.add_argument("--diagnostics", action="store_true")
    parser.add_argument("--at", nargs=2, type=int, metavar=("LINE", "COLUMN"))
    args = parser.parse_args()
    item = next(i for i in cases()[args.case]["inputs"] if i["role"] == args.role)
    require(args.role not in ("compile-dependency", "nonphysical-context")
            and not args.role.startswith("preview-"), "Not a saved editor input")
    source = inside(args.project, args.file)
    require(source.name == item["fileName"] and digest(source) == item["sha256"], "Buffer mismatch")
    report = read(inside(args.run, "report.json"))
    require(report["identity"]["manifestSha256"] == digest(MANIFEST), "Stale manifest")
    point = position(item)
    if args.at:
        require(min(args.at) >= 1, "Positions start at 1")
        point = dict(zip(("line", "column"), args.at))
    require(not args.docs or point, "Specify --at LINE COLUMN for documentation")
    log = {"case": args.case, "input": item, "point": point, "calls": [],
           "manifestSha256": digest(MANIFEST), "complete": False}
    dest = args.run / args.case
    require(dest.resolve() == args.run.resolve() / args.case, "Unsafe output directory")
    with (dest / ("mcp-" + args.role + ".json")).open("x", encoding="utf-8") as output:
        try:
            asyncio.run(asyncio.wait_for(probe(args, log), timeout=120))
            log["complete"] = True
        finally:
            json.dump(log, output, ensure_ascii=False, indent=2)
    print("Inspect visible tab, position, provider and reply completeness manually.")


if __name__ == "__main__":
    main()
