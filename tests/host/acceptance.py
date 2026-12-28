"""Prepare and audit OpenIDEA desktop evidence. Never synthesize a pass."""
import argparse
import hashlib
import json
from pathlib import Path

CONTRACTS = Path(__file__).resolve().parents[2] / "contracts"
MANIFEST = CONTRACTS / "manifest.json"


def require(value, message):
    if not value:
        raise ValueError(message)


def unique(pairs):
    require(len(dict(pairs)) == len(pairs), "Duplicate JSON key")
    return dict(pairs)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def digest(path):
    return sha(path.read_bytes())


def inside(root, name):
    path = root / name
    require(not Path(name).is_absolute() and ".." not in Path(name).parts
            and path.resolve() == root.resolve() / name and path.is_file(), name)
    return path


def units(text):
    return len(text.encode("utf-16-le")) // 2


def position(item):
    """The bridge counts columns in UTF-16 code units, starting at one."""
    offset = item["caretOffsetUtf16"]
    if offset is None:
        return None
    raw = inside(CONTRACTS, item["path"]).read_bytes().decode()
    require(0 <= offset <= units(raw), "Caret outside buffer")
    prefix = raw.encode("utf-16-le")[:2 * offset].decode("utf-16-le")
    return {"line": prefix.count("\n") + 1, "column": 1 + units(prefix.split("\n")[-1])}


def cases():
    """Check the source snapshot, all inputs and stable identities before use."""
    data = read(MANIFEST)
    require(data["schemaVersion"] == 1 and data["purpose"] == "sourceContractsOnly"
            and data["suite"] == "com.kotlinorm.ide.KefsProjectionFixtureTest", "Suite")
    source = data["sources"]["fixture"]
    snapshot = inside(CONTRACTS, source["snapshot"])
    require(digest(snapshot) == source["sha256"], "Fixture changed")
    lines = snapshot.read_text(encoding="utf-8").splitlines()
    result = {}
    methods = set()
    for case in data["cases"]:
        key = case["id"]
        body = "\n".join(lines[case["sourceLine"] - 1:case["endLine"]])
        require(sha(body.encode()) == case["methodSha256"] and key not in result
                and case["method"] not in methods, key)
        methods.add(case["method"])
        roles = set()
        for item in case["inputs"]:
            require(item["role"] not in roles and
                    digest(inside(CONTRACTS, item["path"])) == item["sha256"], key)
            roles.add(item["role"])
        result[key] = case
    require(len(result) >= 49 and all("OI-%03d" % i in result for i in range(1, 50)), "Baseline")
    return result


def identity(args):
    """Bind the staged launcher and every server module as well as the three JARs."""
    receipt = inside(args.package, ".kronos-openidea.json")
    files = read(receipt)
    require({"plugin/plugin.toml", "bin/kronos-openidea", "server/main.py"} <= files.keys(),
            "Incomplete installation")
    for path, expected in files.items():
        require(digest(inside(args.package, path)) == expected, path)
    require(all(p.relative_to(args.package).as_posix() in files
                for p in (args.package / "server").rglob("*.py")), "Untracked server module")
    return {"host": "OpenIDEA", "version": "0.1.62", "kotlin": "2.5.0",
            "pluginId": "kronos-orm.kotlin", "manifestSha256": digest(MANIFEST),
            "package": digest(receipt), "artifacts": {name: digest(getattr(args, name))
                          for name in ("compiler", "plugin", "observer")}}


def prepare(args, suite):
    """Only write a new private evidence directory. No access to the IDE."""
    report = {"identity": identity(args), "loaded": {}, "loadEvidence": {},
              "reviewer": "", "results": {}}
    args.run.mkdir(mode=0o700)
    for key, case in suite.items():
        folder = args.run / key
        folder.mkdir()
        for item in case["inputs"]:
            print(key, item["role"], item["path"], position(item))
        print(key, case["scenario"])
        report["results"][key] = {"method": case["method"], "status": "pending",
                                  "observations": {i["role"]: "" for i in case["inputs"]},
                                  "actual": {}, "ui": {}, "trace": {}, "review": ""}
    (args.run / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False)
                                          + "\n", encoding="utf-8")


def diagnostics(case, actual):
    """Match the fixture's last-use overlap rule, including extra errors."""
    key = case["id"]
    expected = case["assertions"]
    text = inside(CONTRACTS, case["inputs"][0]["path"]).read_bytes().decode()
    rows = actual["diagnostics"]
    require(actual["complete"] is True and isinstance(rows, list), key)
    for row in rows:
        require(row["severity"] in ("ERROR", "WARNING", "INFORMATION", "HINT")
                and isinstance(row["message"], str)
                and 0 <= row["start"] < row["end"] <= units(text), key)
    errors = [row for row in rows if row["severity"] == "ERROR"]
    if case["kind"] == "assertNoEditorErrors":
        require(not errors, key)
        return
    matches = [row for row in rows if row["severity"] == expected["severity"]
               and expected["messageContains"] in row["message"]]
    require(len(matches) == expected["occurrences"] == 1
            and all(row in matches for row in errors), key)
    token = expected["overlapLast"]
    start = units(text[:text.rindex(token)])
    require(matches[0]["start"] < start + units(token) and matches[0]["end"] > start, key)


def assertions(case, actual):
    """Validate structured observations. Human review covers source-only steps."""
    key, kind, expected = case["id"], case["kind"], case["assertions"]
    if kind in ("assertNoEditorErrors", "assertEditorDiagnostic"):
        diagnostics(case, actual)
    elif kind == "assertCompletion":
        labels = actual["labels"]
        require(isinstance(labels, list) and set(expected["include"]) <= set(labels)
                and not set(expected["exclude"]).intersection(labels), key)
    elif kind == "assertPropertyDocumentation":
        require(actual["definition"] == "public final var {property}: {type}".format(**expected)
                and actual["brokenLinks"] == [], key)
        if expected["property"] == "rn":
            require("KronosSelectContext_" in actual["openedLink"], key)
    elif kind == "assertDeclarationNavigation":
        require(actual["opened"] is True and actual["property"] == expected["property"]
                and actual["type"] == expected["type"], key)
    else:
        require(kind == "hostProcedure" and isinstance(actual["steps"], list)
                and actual["steps"], key)
        for step in actual["steps"]:
            require(step["passed"] is True and step["action"].strip()
                    and step["expected"].strip() and step["observed"].strip(), key)


def check(args, suite):
    """Reject stale, reused or absent attachments. Content still needs review."""
    report = read(inside(args.run, "report.json"))
    expected = identity(args)
    require(report["identity"] == expected and report["loaded"] ==
            {k: v for k, v in expected.items() if k != "manifestSha256"}, "Loaded identity")
    require(report["reviewer"].strip() and report["results"].keys() == suite.keys(), "Coverage")
    used = set()

    def evidence(folder, attachment):
        path = inside(args.run, folder / attachment["file"])
        require(path.parent == args.run / folder and path.stat().st_size > 0, str(path))
        value = digest(path)
        require(value == attachment["sha256"] and value not in used, str(path))
        used.add(value)

    evidence(Path("."), report["loadEvidence"])
    for key, case in suite.items():
        row = report["results"][key]
        require(row.keys() == {"method", "status", "observations", "actual", "ui", "trace", "review"}
                and row["status"] == "passed" and row["method"] == case["method"]
                and row["review"].strip(), key)
        require(set(row["observations"]) == {i["role"] for i in case["inputs"]}
                and all(v.strip() for v in row["observations"].values()), key)
        evidence(Path(key), row["ui"])
        evidence(Path(key), row["trace"])
        assertions(case, row["actual"])
    print(len(suite), "desktop records consistent. Verify raw evidence before signing off.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("prepare", "check"))
    parser.add_argument("run", type=Path)
    for artifact in ("package", "compiler", "plugin", "observer"):
        parser.add_argument("--" + artifact, required=True, type=Path)
    options = parser.parse_args()
    (prepare if options.mode == "prepare" else check)(options, cases())
