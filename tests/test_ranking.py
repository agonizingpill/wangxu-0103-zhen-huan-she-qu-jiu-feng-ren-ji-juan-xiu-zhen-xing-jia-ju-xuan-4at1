"""Three real rank routes and immutable versioned retrieval evidence."""
from tests import WorkshopTest


class RankingTests(WorkshopTest):
    def test_rrf_surface_contains_competing_routes_and_stable_positions(self):
        first = self.shortlist()["eligible"][0]
        self.assertEqual(first["kit"], "KIT-COTTON")
        self.assertEqual(first["routes"], {"clearance": 2, "known_fit": 1, "wording": 1})
        self.assertGreater(first["rrf"], .2)
        self.assertEqual(self.shortlist()["eligible"][0], first)

    def test_narrow_query_never_admits_incompatible_advertised_wording(self):
        result = self.shortlist(query="older stamped name round needle cotton")
        self.assertNotIn("KIT-ROUND", {r["kit"] for r in result["eligible"]})
        self.assertIn("KIT-ROUND", {r["kit"] for r in result["rejected"]})

    def test_held_and_remotely_approved_stock_does_not_offer_a_set(self):
        model = self.shortlist(query="linen blind")
        item = next(r for r in model["rejected"] if r["kit"] == "KIT-LINEN")
        self.assertEqual(item["unavailable_units"], {"N-HOLD-8": 2})
        self.assertEqual(item["physical_mismatch"], [])

    def test_physically_invalid_historical_evidence_cannot_inflate_scores(self):
        bad = {"ticket": "QUOTE-99", "kit": "KIT-COTTON", "needle_system": "round-16",
               "foot_mount": "low-shank", "textile": "cotton", "threaded_ok": True}
        self.reject("fit-evidence", bad, role="operator")
        self.assertEqual(self.shortlist()["eligible"][0]["routes"]["known_fit"], 1)

    def test_duplicate_id_with_different_repair_terms_is_rejected(self):
        old = self.shortlist()
        self.reject("recommend-kit", {"recommendation": "LOOK-01", "machine": "MACHINE-17", "query": "repair lining"},
                    role="viewer")
        self.assertEqual(self.call("recommendation-note", {"recommendation": "LOOK-01"})["record"], old)

    def test_new_guide_recomputes_hits_and_preserves_origin_evidence(self):
        first = self.shortlist()
        self.call("open-guide", {"guide": "GUIDE-02", "parent": "GUIDE-01"})
        self.call("change-guide", {"guide": "GUIDE-02", "kit": "KIT-COTTON", "action": "exclude"}, "operator")
        self.release_guide()
        future = self.shortlist(recommendation="LOOK-02")
        self.assertEqual(first["guide"], "GUIDE-01")
        self.assertEqual(future["guide"], "GUIDE-02")
        self.assertEqual([r["kit"] for r in future["eligible"]], ["KIT-DENIM"])
        self.assertEqual(self.call("recommendation-note", {"recommendation": "LOOK-01"})["usage"]["reason"], "stale_guide")
