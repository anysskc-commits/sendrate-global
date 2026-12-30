"""Tests for the owner issue-comment approval flow, rejected-source pruning and fail-closed behaviour."""
import copy
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import admin_approval as A  # noqa: E402


class TestOwnerCommentFlow(unittest.TestCase):
    def test_parse_commands(self):
        self.assertEqual(A.parse_command("/sources"), ("sources", None, ""))
        self.assertEqual(A.parse_command("/approve ime"), ("approve", "ime", ""))
        self.assertEqual(A.parse_command("\n/reject ime-qar too old\n"), ("reject", "ime-qar", "too old"))
        self.assertEqual(A.parse_command("/approve")[0], "invalid")
        self.assertEqual(A.parse_command("/sources ime")[0], "invalid")
        self.assertIsNone(A.parse_command("/delete ime"))
        self.assertIsNone(A.parse_command("hello"))
        self.assertNotEqual((A.parse_command("/approve ime; rm -rf /") or (None,))[0], "approve")

    def test_workflow_is_owner_comment_only(self):
        wf = (ROOT / ".github/workflows/provider-approval.yml").read_text()
        self.assertIn("issue_comment", wf)
        self.assertNotRegex(wf, r"(?m)^\s+workflow_dispatch:")
        self.assertIn("github.event.comment.user.login == github.repository_owner", wf)
        self.assertIn("author_association == 'OWNER'", wf)
        self.assertIn("github.event.issue.pull_request", wf)
        self.assertIn("pages/builds", wf)
        self.assertIn("gulf-rate-refresh", wf)

    def _copy_state(self, tmp):
        tmp = Path(tmp)
        reg = tmp / "approved-sources.json"
        shutil.copy(ROOT / "config/approved-sources.json", reg)
        files = []
        for name in ("published-rates.json", "gulf-rates.json"):
            pair = []
            for side in ("web", "docs"):
                d = tmp / side
                d.mkdir(exist_ok=True)
                shutil.copy(ROOT / side / "data" / name, d / name)
                pair.append(d / name)
            files.append(tuple(pair))
        return reg, files

    def test_reject_comment_removes_already_published_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            reg, files = self._copy_state(tmp)
            body = Path(tmp) / "body.txt"; body.write_text("/reject ime test\n")
            reply = Path(tmp) / "reply.md"; changed = Path(tmp) / "changed.txt"
            old = A.DATA_FILES
            A.DATA_FILES = files
            try:
                A.main(["--registry", str(reg), "--no-mirror", "comment", "--body-file", str(body),
                        "--reply-file", str(reply), "--changed-file", str(changed)])
            finally:
                A.DATA_FILES = old
            self.assertEqual(changed.read_text().strip(), "true")
            self.assertIn("ime", json.loads(reg.read_text())["rejected"])
            for pair in files:
                for f in pair:
                    rows = json.loads(f.read_text())["providers"]
                    self.assertFalse([e for e in rows if A.entry_source_id(e, {"ime"}) == "ime"], f)
                    self.assertTrue(rows, f)
            self.assertIn("rejected", reply.read_text())

    def test_missing_registry_fails_closed(self):
        src = A.all_code_sources()
        ok, quarantined = A.filter_approved_sources(list(src.values()), None, log=lambda *_: None)
        self.assertEqual(ok, [])
        self.assertEqual(len(quarantined), len(src))
        gulf = [s for s in src.values() if s["id"] in {x["id"] for x in __import__("fetch_gulf_rates").SOURCES}]
        self.assertTrue(gulf)
        for s in gulf:
            self.assertEqual(A.check_source(s, None)[0], "pending")

    def test_gulf_sources_are_gated(self):
        import fetch_gulf_rates as G
        reg = A.load_registry()
        gulf_ids = [s["id"] for s in G.SOURCES]
        self.assertTrue(gulf_ids)
        reg = copy.deepcopy(reg)
        victim = gulf_ids[0]
        reg["approved"].pop(victim, None)
        reg["rejected"][victim] = {"status": "rejected", "note": "test"}
        ok, _ = A.filter_approved_sources(G.SOURCES, reg, log=lambda *_: None)
        self.assertNotIn(victim, [s["id"] for s in ok])
        self.assertEqual(len(ok), len(G.SOURCES) - 1)
        fetcher = (ROOT / "scripts/fetch_published_rates.py").read_text()
        self.assertIn("gulf_sources, q_gulf = A.filter_approved_sources(gulf_sources", fetcher)

    def test_frontend_fails_closed(self):
        js = (ROOT / "web/home.js").read_text()
        self.assertIn("if (!approvalLoaded || !approvedSources) return false;", js)
        self.assertNotIn("if (!approvedSources) return true;", js)
        self.assertIn("source approval list could not be checked", js)


if __name__ == "__main__":
    unittest.main()
