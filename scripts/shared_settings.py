#!/usr/bin/env python3
"""Read and export the Kronos KEFS project profile as data only.

This adapter handles the exact project profile used by OI-049. It does not
resolve Maven artifacts, run project hooks or change an editor's settings.
Unknown components and plugins are rejected to avoid a lossy rewrite.
"""

import argparse
from dataclasses import dataclass
from pathlib import Path
import re
import xml.etree.ElementTree as ET


LIMIT = 32 * 1024
MACRO = "$PROJECT_DIR$/"
BOOTSTRAP = "build/repository/bootstrap"
PLUGIN = "Kronos"
COORDINATE = "com.kotlinorm:kronos-compiler-plugin"
OPTIONS = ("repositories", "plugins", "pluginsReplacements", "pluginsRepos")
REMOTE = (
    ("Kronos Maven Central", "https://repo.maven.apache.org/maven2"),
    ("Sonatype Snapshots", "https://central.sonatype.com/repository/maven-snapshots"),
)


@dataclass(frozen=True)
class Settings:
    """Normalized runtime data. The bootstrap location is absolute only in memory."""

    coordinate: str
    version_matching: str
    enabled: bool
    ignore_exceptions: bool
    repositories: tuple[tuple[str, str, str], ...]


def profile(project_root: Path) -> Settings:
    """Expand only the known macro and refuse a bootstrap path escaping the project."""
    root = project_root.resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Expected an existing project directory")
    local = root / BOOTSTRAP
    if not local.resolve().is_relative_to(root):
        raise ValueError("Bootstrap repository escapes project")
    return Settings(COORDINATE, "EXACT", True, False, (
        ("Kronos Bootstrap", str(local), "PATH"),
        *((name, value, "URL") for name, value in REMOTE),
    ))


def _element(node: ET.Element, tag: str, attributes: set[str]) -> None:
    """Reject extra attributes, namespaces and text that export would discard."""
    if (node.tag != tag or set(node.attrib) != attributes
            or (node.text or "").strip() or (node.tail or "").strip()):
        raise ValueError(f"Invalid KEFS {tag} element")


def _maps(data: bytes) -> dict[str, dict[str, str]]:
    """Accept a bounded UTF-8 document without DTDs, entities or processing instructions."""
    if len(data) > LIMIT:
        raise ValueError("KEFS document exceeds size limit")
    text = data.decode("utf-8-sig")
    # Decode first so a UTF-16 or UTF-32 declaration cannot bypass the markup check.
    text = re.sub(r"""^<\?xml\s+version=["']1\.0["'](?:\s+encoding=["']UTF-8["'])?\s*\?>""",
                  "", text, count=1, flags=re.IGNORECASE)
    if "\x00" in text or "<!" in text or "<?" in text:
        raise ValueError("Unsupported XML declaration or markup")
    try:
        root = ET.fromstring(text)
    except ET.ParseError as error:
        raise ValueError("Malformed KEFS XML") from error
    _element(root, "project", {"version"})
    if root.get("version") != "4" or len(root) != 1:
        raise ValueError("Expected one project component at version 4")
    component = root[0]
    _element(component, "component", {"name"})
    if component.get("name") != "KotlinPluginsSettings":
        raise ValueError("Missing KotlinPluginsSettings")
    result = {}
    for option in component:
        _element(option, "option", {"name"})
        name = option.attrib["name"]
        if name not in OPTIONS or name in result or len(option) != 1:
            raise ValueError("Unknown, repeated or invalid KEFS option")
        _element(option[0], "map", set())
        entries = {}
        for entry in option[0]:
            _element(entry, "entry", {"key", "value"})
            key = entry.attrib["key"]
            if len(entry) or key in entries:
                raise ValueError("Duplicate or nested KEFS entry")
            entries[key] = entry.attrib["value"]
        result[name] = entries
    if set(result) != set(OPTIONS):
        raise ValueError("Incomplete KEFS project profile")
    return result


def import_settings(data: bytes, project_root: Path) -> Settings:
    """Resolve repository references in plugin order before normalizing the profile."""
    tables = _maps(data)
    if tables["pluginsReplacements"] or any(set(tables[k]) != {PLUGIN} for k in ("plugins", "pluginsRepos")):
        raise ValueError("Expected the single Kronos plugin without replacements")
    matching, enabled, ignored, coordinate = tables["plugins"][PLUGIN].split(";")
    if enabled not in ("true", "false") or ignored not in ("true", "false"):
        raise ValueError("Invalid plugin flags")
    order = tables["pluginsRepos"][PLUGIN].split(";")
    if len(order) != 3 or len(set(order)) != 3 or set(order) != set(tables["repositories"]):
        raise ValueError("Invalid Kronos repository references")
    expected = profile(project_root)
    repos = []
    for name in order:
        value, kind = tables["repositories"][name].split(";")
        if kind == "PATH":
            if value != MACRO + BOOTSTRAP:
                raise ValueError("Expected the shared project bootstrap macro")
            value = expected.repositories[0][1]
        repos.append((name, value, kind))
    state = Settings(coordinate, matching, enabled == "true", ignored == "true", tuple(repos))
    if state != expected:
        raise ValueError("Unexpected Kronos plugin settings or repository")
    return state


def export_settings(state: Settings, project_root: Path) -> bytes:
    """Revalidate the state and collapse the project path before writing portable XML."""
    if state != profile(project_root):
        raise ValueError("Profile belongs to another project or contains unsupported settings")
    root = ET.Element("project", version="4")
    component = ET.SubElement(root, "component", name="KotlinPluginsSettings")
    maps = {name: ET.SubElement(ET.SubElement(component, "option", name=name), "map") for name in OPTIONS}
    for name, value, kind in state.repositories:
        portable = MACRO + BOOTSTRAP if kind == "PATH" else value
        ET.SubElement(maps["repositories"], "entry", key=name, value=f"{portable};{kind}")
    descriptor = (state.version_matching, str(state.enabled).lower(),
                  str(state.ignore_exceptions).lower(), state.coordinate)
    ET.SubElement(maps["plugins"], "entry", key=PLUGIN, value=";".join(descriptor))
    ET.SubElement(maps["pluginsRepos"], "entry", key=PLUGIN,
                  value=";".join(repo[0] for repo in state.repositories))
    ET.indent(root)
    return ET.tostring(root, encoding="utf-8") + b"\n"


def round_trip(data: bytes, project_root: Path) -> bytes:
    """Run two independent persistence cycles and verify semantic and byte stability."""
    before = import_settings(data, project_root)
    previous = None
    state = before
    for _ in range(2):
        current = export_settings(state, project_root)
        state = import_settings(current, project_root)
        if state != before or previous is not None and previous != current:
            raise ValueError("Shared project settings changed during normalization")
        previous = current
    return current


def read_project(project_root: Path) -> bytes:
    """Only read the project's regular settings file. Reject symlinks outside that root."""
    root = project_root.resolve(strict=True)
    source = (root / ".idea" / "kotlin-plugins.xml").resolve(strict=True)
    if not source.is_relative_to(root) or not source.is_file():
        raise ValueError("Expected an in-project settings file")
    with source.open("rb") as handle:
        return handle.read(LIMIT + 1)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", required=True, type=Path)
    parser.add_argument("--output", type=Path, help="Optional new XML file. Never overwrites an existing file.")
    args = parser.parse_args()
    try:
        result = round_trip(read_project(args.project_root), args.project_root)
        if args.output:
            with args.output.open("xb") as output:
                output.write(result)
    except (ValueError, OSError, RuntimeError) as error:
        parser.error(str(error))
    print("OI-049 standalone XML adapter only, two stable cycles. OpenIDEA host unverified.")


if __name__ == "__main__":
    main()
