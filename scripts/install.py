#!/usr/bin/env python3
"""Stage a launcher and a native plugin manifest without touching IDE state."""

import argparse
import hashlib
import json
from pathlib import Path
import sys

SOURCE = Path(__file__).resolve().parents[1]
RECEIPT = ".kronos-openidea.json"
LAUNCHER = Path("bin/kronos-openidea")
PACKAGE = {LAUNCHER: LAUNCHER, Path("plugin/plugin.toml"): Path("plugin.toml"),
           Path("plugin/LICENSE"): Path("LICENSE"),
           Path("plugin/icon.svg"): Path("icon.svg"),
           Path("plugin/description.md"): Path("description.md"),
           Path("plugin/description.zh-CN.md"): Path("description.zh-CN.md")}


def payload() -> dict[Path, Path]:
    """Only package the launcher, manifest, license and server modules. Never run hooks."""
    files = dict(PACKAGE)
    server = SOURCE / "server"
    if server.is_symlink() or not (server / "main.py").is_file():
        raise ValueError("Expected server/main.py in this checkout")
    for module in sorted(server.rglob("*.py")):
        relative = module.relative_to(SOURCE)
        files[relative] = relative
    for relative in files.values():
        source = SOURCE / relative
        if not source.is_file() or source.resolve() != source:
            raise ValueError(f"Expected a regular source file: {relative}")
    return files


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def install(prefix: Path) -> None:
    """Create a new private directory. Roll back only paths created by this invocation."""
    files = payload()
    prefix.mkdir(mode=0o700)
    created = []
    hashes = {}
    try:
        # Keep the IDE package separate from the external executable it can authorize.
        for target, source in files.items():
            path = prefix / target
            path.parent.mkdir(parents=True, exist_ok=True)
            data = (SOURCE / source).read_bytes()
            with path.open("xb") as stream:
                created.append(path)
                stream.write(data)
            path.chmod(0o700 if target == LAUNCHER else 0o600)
            hashes[target.as_posix()] = digest(data)
        with (prefix / RECEIPT).open("x", encoding="utf-8") as stream:
            created.append(prefix / RECEIPT)
            json.dump(hashes, stream, sort_keys=True, indent=2)
    except BaseException:
        for path in reversed(created):
            path.unlink(missing_ok=True)
        remove_empty_dirs(prefix)
        raise
    print(f"Add to the IDE's PATH: {prefix / 'bin'}")
    print(f"Install from OpenIDEA: {prefix / 'plugin/plugin.toml'}")


def remove_empty_dirs(prefix: Path) -> None:
    """Delete empty installation directories only, deepest first."""
    for path in sorted(prefix.rglob("*"), reverse=True):
        if path.is_dir() and not path.is_symlink():
            path.rmdir()
    prefix.rmdir()


def uninstall(prefix: Path) -> None:
    """Refuse modified or unexpected content before removing any installed file."""
    receipt = prefix / RECEIPT
    if prefix.is_symlink() or receipt.is_symlink() or not receipt.is_file():
        raise ValueError("No local Kronos installation receipt at this prefix")
    hashes = json.loads(receipt.read_text(encoding="utf-8"))
    if not isinstance(hashes, dict) or not {"bin/kronos-openidea", "plugin/plugin.toml", "plugin/LICENSE"} <= hashes.keys():
        raise ValueError("Invalid installation receipt")

    # Enumerate the real tree. A receipt entry can never instruct us to follow a path.
    found = {}
    directories = set()
    for path in prefix.rglob("*"):
        rel = path.relative_to(prefix)
        if path.is_symlink():
            raise ValueError(f"Unexpected symbolic link: {rel}")
        if path.is_dir():
            directories.add(rel)
        elif path != receipt:
            if not path.is_file() or (rel not in PACKAGE and not (rel.parts[0] == "server" and rel.suffix == ".py")):
                raise ValueError(f"Unexpected file: {rel}")
            found[rel] = digest(path.read_bytes())
    expected_dirs = {d for rel in found for d in rel.parents if d != Path(".")}
    if directories != expected_dirs or {p.as_posix(): h for p, h in found.items()} != hashes:
        raise ValueError("Installation contents changed. Inspect the prefix before removing it.")
    for path in found:
        (prefix / path).unlink()
    receipt.unlink()
    remove_empty_dirs(prefix)
    print(f"Removed local Kronos files from {prefix}")


def main() -> None:
    """Use an explicit directory and never infer an OpenIDEA data or settings path."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("install", "uninstall"))
    parser.add_argument("--prefix", required=True, type=Path, help="Dedicated absolute install directory")
    args = parser.parse_args()
    prefix = args.prefix.expanduser()
    if sys.version_info < (3, 10):
        parser.error("Python 3.10 or newer required")
    if not prefix.is_absolute() or ".." in prefix.parts or prefix == Path(prefix.anchor):
        parser.error("Choose a dedicated absolute directory under an existing parent")
    try:
        (install if args.action == "install" else uninstall)(prefix)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
