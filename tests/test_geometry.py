"""Precision component typing and signed guide lifecycle."""
from tests import WorkshopTest


class GeometryTests(WorkshopTest):
    def test_separate_foot_and_needle_skus_are_required(self):
        self.reject("register-kit", {
            "kit": "KIT-X", "heading": "Mismatched parts", "textile": "cotton", "bench_note": "Physical trial",
            "needle": "F-LOW-6", "foot": "N-FLAT-2", "needle_units": 2,
        })
        result = self.call("inspect-guide", {"guide": "GUIDE-01"})
        self.assertNotIn("KIT-X", {row["code"] for row in result["sets"]})

    def test_different_mount_and_system_are_hard_exclusions(self):
        result = self.shortlist()
        bad = {row["kit"]: row["physical_mismatch"] for row in result["rejected"]}
        self.assertEqual(bad["KIT-ROUND"], ["needle_system"])
        self.assertEqual(bad["KIT-CLIP"], ["foot_mount"])

    def test_needle_projection_can_fail_independently_of_foot_width(self):
        self.gauge(max_projection=36)
        pick = self.shortlist()
        checks = {row["kit"]: row["physical_mismatch"] for row in pick["rejected"]}
        self.assertEqual(checks["KIT-DENIM"], ["needle_projection"])
        self.assertEqual(pick["eligible"][0]["kit"], "KIT-COTTON")

    def test_caution_raises_width_constraint_after_snapshot(self):
        self.gauge(max_foot_width=8)
        pick = self.shortlist()
        checks = {row["kit"]: row["physical_mismatch"] for row in pick["rejected"]}
        self.assertEqual(checks["KIT-DENIM"], ["foot_width"])

    def test_prepared_version_digest_changes_when_kit_is_excluded(self):
        self.call("open-guide", {"guide": "GUIDE-02", "parent": "GUIDE-01"})
        prior = self.call("inspect-guide", {"guide": "GUIDE-02"})["working_fingerprint"]
        self.call("change-guide", {"guide": "GUIDE-02", "kit": "KIT-DENIM", "action": "exclude"}, "operator")
        self.reject("publish-guide", {"guide": "GUIDE-02", "fingerprint": prior, "slip": "OLD-STAMP"})
        result = self.release_guide()
        self.assertEqual(result["guide"]["state"], "current")
        self.assertNotIn("KIT-DENIM", {r["code"] for r in result["sets"]})

    def test_old_current_version_cannot_be_edited(self):
        self.reject("change-guide", {"guide": "GUIDE-01", "kit": "KIT-COTTON", "action": "exclude"}, role="operator")
        self.assertEqual(self.shortlist()["eligible"][0]["kit"], "KIT-COTTON")
