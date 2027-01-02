"""Unit tests for the SendRate provider source admin approval system."""
import copy
import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import admin_approval as A  # noqa: E402
import fetch_gulf_rates as G  # noqa: E402
import fetch_published_rates as P  # noqa: E402

NOW = dt.datetime(2026, 12, 30, 14, 0, tzinfo=dt.timezone.utc)


class TestAdminApproval(unittest.TestCase):
    def test_committed_registry_exists_valid_and_synced(self):
        reg = A.load_registry()
        self.assertIsNotNone(reg)
        self.assertEqual(reg["schema"], 1)
        rc = A.main(["verify"])
        self.assertEqual(rc, 0)
        # Every configured source is approved, or is registered as waiting for the owner.
        all_sources = A.all_code_sources()
        self.assertGreaterEqual(len(all_sources), 20)
        for sid, src in all_sources.items():
            status, reason = A.check_source(src, reg)
            if status == "pending" and reg["pending"].get(sid, {}).get("configHash") == A.config_hash(src):
                continue
            self.assertEqual(status, "approved", f"{sid} should be approved, got {status}: {reason}")

    def test_new_source_is_quarantined_until_approved(self):
        reg = A.load_registry()
        new_src = {
            "id": "unapproved-test-ae",
            "provider": "Unapproved Test Exchange",
            "country": "AE",
            "url": "https://example.com/rates",
            "kind": "Test rate",
        }
        status, reason = A.check_source(new_src, reg)
        self.assertEqual(status, "pending")
        self.assertEqual(reason, "new_source")
        logs = []
        ok, quarantined = A.filter_approved_sources([new_src], reg, log=logs.append)
        self.assertEqual(ok, [])
        self.assertEqual(len(quarantined), 1)
        self.assertEqual(quarantined[0]["id"], "unapproved-test-ae")

    def test_modified_source_config_is_quarantined(self):
        reg = A.load_registry()
        ime = copy.deepcopy(next(s for s in G.SOURCES if s["id"] == "ime"))
        self.assertEqual(A.check_source(ime, reg)[0], "approved")
        ime["url"] = "https://tampered.example.com/ime"
        status, reason = A.check_source(ime, reg)
        self.assertEqual(status, "pending")
        self.assertIn("config_modified", reason)

    def test_reject_and_reapprove_cli_flow(self):
        with tempfile.TemporaryDirectory() as td:
            reg_path = Path(td) / "approved-sources.json"
            self.assertEqual(A.main(["--registry", str(reg_path), "--no-mirror", "init"]), 0)
            reg = A.load_registry(reg_path)
            self.assertIn("ime", reg["approved"])

            # Reject ime
            self.assertEqual(
                A.main(["--registry", str(reg_path), "--no-mirror", "--by", "owner", "--note", "Paused", "reject", "ime"]),
                0,
            )
            reg = A.load_registry(reg_path)
            self.assertNotIn("ime", reg["approved"])
            self.assertIn("ime", reg["rejected"])
            ime = next(s for s in G.SOURCES if s["id"] == "ime")
            self.assertEqual(A.check_source(ime, reg)[0], "rejected")

            # Re-approve ime
            self.assertEqual(
                A.main(["--registry", str(reg_path), "--no-mirror", "--by", "owner", "--note", "Verified", "approve", "ime"]),
                0,
            )
            reg = A.load_registry(reg_path)
            self.assertIn("ime", reg["approved"])
            self.assertNotIn("ime", reg["rejected"])
            self.assertEqual(A.check_source(ime, reg)[0], "approved")

    def test_build_quarantines_unapproved_source_without_blocking_approved(self):
        reg = copy.deepcopy(A.load_registry())
        # Reject one source in memory
        reg["rejected"]["dcom-jp"] = reg["approved"].pop("dcom-jp")
        ok_pub, q_pub = A.filter_approved_sources(P.SOURCES, reg, log=lambda _: None)
        self.assertTrue(all(s["id"] != "dcom-jp" for s in ok_pub))
        self.assertIn("dcom-jp", [q["id"] for q in q_pub])
        self.assertTrue(all(q["id"] == "dcom-jp" or q["id"] in reg["pending"] for q in q_pub))
        self.assertGreater(len(ok_pub), 5)

    def test_provider_correction(self):
        self.assertEqual(A.parse_command("/provider taptap-send send=GB,US"), ("provider", "taptap-send", ["send=GB,US"]))
        self.assertEqual(A.parse_command("/provider taptap-send")[0], "invalid")
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "r.json"
            path.write_text(A.RESEARCH_PATH.read_text(encoding="utf-8"), encoding="utf-8")
            r = A.correct_provider("taptap-send", ["send=us,GB", "website=https://www.taptapsend.com/", "reason=terms_restrict"], path)
            self.assertEqual(r["sendCountries"], ["GB", "US"])
            before = path.read_text(encoding="utf-8")
            for bad in (["website=javascript:alert(1)"], ["website=http://x.com/"], ["send=USA"], ["reason=because"], ["name=x"]):
                with self.assertRaises(ValueError):
                    A.correct_provider("taptap-send", bad, path)
            with self.assertRaises(ValueError):
                A.correct_provider("nobody", ["send=GB"], path)
            self.assertEqual(path.read_text(encoding="utf-8"), before)


if __name__ == "__main__":
    unittest.main()
