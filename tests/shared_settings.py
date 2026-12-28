#!/usr/bin/env python3
"""Standalone persistence tests for OI-049. No KEFS/IDE process or compiler is launched."""

import argparse
from dataclasses import replace
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from shared_settings import LIMIT, export_settings, import_settings, read_project, round_trip


# Independent specimen of the four maps persisted by the KEFS reference project.
# Keep it independent of the exporter so two complementary bugs cannot self-validate.
FIXTURE = b"""<project version="4">
  <component name="KotlinPluginsSettings">
    <option name="repositories">
      <map>
        <entry key="Kronos Bootstrap" value="$PROJECT_DIR$/build/repository/bootstrap;PATH" />
        <entry key="Kronos Maven Central" value="https://repo.maven.apache.org/maven2;URL" />
        <entry key="Sonatype Snapshots" value="https://central.sonatype.com/repository/maven-snapshots;URL" />
      </map>
    </option>
    <option name="plugins">
      <map>
        <entry key="Kronos" value="EXACT;true;false;com.kotlinorm:kronos-compiler-plugin" />
      </map>
    </option>
    <option name="pluginsReplacements">
      <map />
    </option>
    <option name="pluginsRepos">
      <map>
        <entry key="Kronos" value="Kronos Bootstrap;Kronos Maven Central;Sonatype Snapshots" />
      </map>
    </option>
  </component>
</project>"""


class SharedProjectSettings(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.project = self.base / "module & 共享"
        self.project.mkdir()

    def test_procedure_identity(self):
        """Require the upstream settings procedure even though it has no Kotlin input."""
        locks = json.loads((ROOT / "contracts/procedure-lock.json").read_text(encoding="utf-8"))
        self.assertEqual(locks["OI-049"], "6a0ea8d949de7c027a62bdaaab2a7d7a3bf72e4d3d5cb9ee87ecf88ab4bbd13a")

    def test_project_relocation_and_two_round_trips(self):
        """Exercise macro expansion independently for two real roots and both cycles."""
        other = self.base / "other"
        other.mkdir()
        data = b'<?xml version="1.0" encoding="UTF-8"?>\r\n' + FIXTURE
        with patch("socket.socket", side_effect=AssertionError("Network access")), \
                patch("subprocess.Popen", side_effect=AssertionError("Process launch")):
            for root in (self.project, other):
                for _ in range(2):
                    state = import_settings(data, root)
                    self.assertEqual(state.coordinate, "com.kotlinorm:kronos-compiler-plugin")
                    self.assertEqual(state.version_matching, "EXACT")
                    self.assertIs(state.enabled, True)
                    self.assertIs(state.ignore_exceptions, False)
                    self.assertEqual(state.repositories, (
                        ("Kronos Bootstrap", str(root / "build/repository/bootstrap"), "PATH"),
                        ("Kronos Maven Central", "https://repo.maven.apache.org/maven2", "URL"),
                        ("Sonatype Snapshots", "https://central.sonatype.com/repository/maven-snapshots", "URL"),
                    ))
                    data = export_settings(state, root)
                    self.assertEqual(data.strip(), FIXTURE)
                    self.assertNotIn(str(root).encode(), data)
                self.assertEqual(round_trip(data, root), data)
                self.assertEqual(list(root.iterdir()), [])

    def test_invalid_profile_and_untrusted_xml(self):
        """External resources, hidden duplicates and altered plugin semantics are rejected."""
        changed = [
            (b"EXACT", b"ANY"), (b"true;false", b"false;false"), (b"true;false", b"true;true"),
            (b"com.kotlinorm:", b"other:"), (b"Kronos Bootstrap;", b"Kronos Maven Central;"),
            (b"maven.apache.org", b"attacker.example"), (b"https://", b"file:///"),
            (b"$PROJECT_DIR$/build", b"$PROJECT_DIR$/../build"),
            (b"$PROJECT_DIR$", b"/tmp"), (b";PATH", b";URL"),
            (b'key="Kronos Maven Central"', b'key="Kronos Bootstrap"'),
            (b'<map />', b'<map><entry key="Kronos" value="replacement" /></map>'),
            (b'pluginsReplacements', b'pluginsRepos'), (b'version="4"', b'version="3"'),
        ]
        payloads = [FIXTURE.replace(left, right, 1) for left, right in changed]
        payloads.extend((
            b'<!DOCTYPE project SYSTEM "file:///etc/passwd">' + FIXTURE,
            b'<!DOCTYPE project [<!ENTITY text "Kronos">]>' + FIXTURE,
            b'<?xml-stylesheet href="https://example.invalid/"?>' + FIXTURE,
            FIXTURE.decode().encode("utf-16"), FIXTURE[:100], b" " * LIMIT + FIXTURE,
        ))
        for i, payload in enumerate(payloads):
            with self.subTest(case=i), self.assertRaises(ValueError):
                import_settings(payload, self.project)
        state = import_settings(FIXTURE, self.project)
        with self.assertRaises(ValueError):
            export_settings(replace(state, ignore_exceptions=True), self.project)

    def test_escape_and_symlinks(self):
        """Check both read boundaries, including the repository's non-existent child path."""
        outside = self.base / "outside"
        outside.mkdir()
        (outside / "kotlin-plugins.xml").write_bytes(FIXTURE)
        (self.project / ".idea").symlink_to(outside, target_is_directory=True)
        with self.assertRaises(ValueError):
            read_project(self.project)
        (self.project / "build").symlink_to(outside, target_is_directory=True)
        with self.assertRaises(ValueError):
            import_settings(FIXTURE, self.project)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, help="Also validate a trusted Kronos project, read-only")
    args = parser.parse_args()
    result = unittest.TextTestRunner(verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(SharedProjectSettings))
    if not result.wasSuccessful():
        raise SystemExit(1)
    if args.project_root:
        output = round_trip(read_project(args.project_root), args.project_root)
        if output.strip() != FIXTURE:
            raise ValueError("Project settings do not normalize to the reference profile")
    print("OI-049 standalone settings checks only. No host verification.")
