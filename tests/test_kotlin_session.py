"""Regression tests for projection evidence and native diagnostics."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
from kotlin_session import KotlinSession, confirmed_member
from main import Server
from lsp_documents import Document


class DiagnosticOwnership(unittest.TestCase):
    """A missing alias stays an error even when another property resolves."""

    def setUp(self):
        self.doc = Document('val s = "🚀"; ranked.select { [it.uid] }; it.missing', 1)
        index = self.doc.text.index('it.uid')
        self.snapshot = {"receivers": [{"start": self.doc.units(index), "end": self.doc.units(index + 2),
                                       "members": [{"name": "uid", "type": "Int?"}]}], "diagnostics": []}

    def item(self, text, code="UNRESOLVED_REFERENCE", message="unresolved"):
        start = self.doc.text.index(text)
        return dict(range=self.doc.span(self.doc.units(start), self.doc.units(start + len(text))),
                    code=code, message=message)

    def test_unknown_member(self):
        self.assertTrue(confirmed_member(self.doc, self.snapshot, self.item("uid")))
        for token in ("missing", "it", "it.uid", "ui"):
            self.assertFalse(confirmed_member(self.doc, self.snapshot, self.item(token)))

    def test_brackets(self):
        error = self.item("[it.uid]", "CANNOT_INFER_PARAMETER_TYPE", "Cannot infer T of listOf")
        self.assertTrue(confirmed_member(self.doc, self.snapshot, error))
        self.assertFalse(confirmed_member(self.doc, self.snapshot, dict(error, message="unrelated")))
        self.assertFalse(confirmed_member(self.doc, self.snapshot, dict(error, code="TYPE_MISMATCH")))
        self.assertFalse(confirmed_member(self.doc, dict(self.snapshot, receivers=[]), error))
        self.assertFalse(confirmed_member(self.doc, dict(self.snapshot, diagnostics=[{"severity": 1}]), error))

    def test_stale_or_invalid_ranges(self):
        self.assertFalse(confirmed_member(self.doc, None, self.item("uid")))
        self.assertFalse(confirmed_member(self.doc, self.snapshot, dict(self.item("uid"), range={})))


class ProjectionTiming(unittest.TestCase):
    """OpenIDEA can ask for diagnostics before the first FIR snapshot is ready."""

    def setUp(self):
        self.uri = "file:///module/Projection.kt"
        self.server = Server()
        self.sent = []
        self.server.kotlin = self.session = KotlinSession(self.server, None, lambda **m: self.sent.append(m))
        self.server.views = type("Views", (), {"root": Path("/module"), "clear": lambda *args: None})()
        self.server.submit = lambda job: None
        doc = Document("val uid: Int? = row.uid; row.missing", 1)
        self.server.documents[self.uri] = doc
        self.snapshot = {"receivers": [{"start": 16, "end": 19, "members": [{"name": "uid", "type": "Int?"}]}],
                         "diagnostics": []}
        self.uid = dict(code="UNRESOLVED_REFERENCE", range=doc.span(20, 23))
        self.missing = dict(code="UNRESOLVED_REFERENCE", range=doc.span(29, 36))
        self.items = [self.uid, self.missing]
        self.addCleanup(self.server.compiler.shutdown)

    def pull(self, request=1):
        self.session.pulls[request] = (self.uri, 1)
        self.session.handle(dict(id=request, result=dict(kind="full", resultId="native", items=self.items)))

    def test_early_pull_matches_warm_pull(self):
        self.pull()
        self.assertFalse(self.sent)
        with patch("main.analyze", return_value=self.snapshot), patch("main.send"):
            self.server.compute(self.server.job(self.uri, None))
        self.pull(2)
        self.assertEqual(self.sent, [dict(id=i, result=dict(kind="full", items=[self.missing])) for i in (1, 2)])

    def test_opt_in_preserves_native_actions_and_rejects_stale_edits(self):
        native = {"title": "Import Kotlin symbol"}
        fix = {"title": "Add @OptIn(UnsafeProjectionOverride::class)"}
        current = self.server.documents[self.uri]
        for key, doc, expected in [(4, current, [native, fix]), (5, Document("new", 2), [native])]:
            self.session.actions[key] = self.uri, current, [fix]
            self.server.documents[self.uri] = doc
            self.session.handle(dict(id=key, result=[native]))
            self.assertEqual(self.sent[-1]["result"], expected)

    def test_push_waits_for_fir(self):
        with patch("main.send") as send, patch("main.analyze", return_value=self.snapshot):
            self.session.handle(dict(method="textDocument/publishDiagnostics",
                                     params=dict(uri=self.uri, version=1, diagnostics=self.items)))
            send.assert_not_called()
            self.server.compute(self.server.job(self.uri, None))
            self.assertEqual(send.call_args.kwargs["params"]["diagnostics"], [self.missing])

    def test_failed_analysis_keeps_kotlin_errors(self):
        self.pull()
        with patch("main.analyze", side_effect=RuntimeError()), patch("main.send"):
            self.server.compute(self.server.job(self.uri, None))
        self.assertEqual(self.sent[0]["result"]["items"], self.items)

    def test_closed_or_cancelled_pull_is_not_replayed(self):
        self.pull()
        self.pull(2)
        with patch("main.error") as error:
            self.server.cancel(1)
            self.server.invalidate()
            self.assertEqual([(c.args[0], c.args[1]) for c in error.call_args_list], [(1, -32800), (2, -32801)])
        self.assertFalse(self.sent)


if __name__ == "__main__":
    unittest.main()
