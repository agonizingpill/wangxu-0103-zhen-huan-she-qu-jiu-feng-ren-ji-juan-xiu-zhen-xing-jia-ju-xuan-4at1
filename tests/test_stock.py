"""Actual consumable quantities, isolation, and competing reservations."""
from concurrent.futures import ThreadPoolExecutor

from runtime.errors import BusinessError
from tests import WorkshopTest, STATION


class StockTests(WorkshopTest):
    def stock(self, sku):
        return self.call("stock-report", {"station": STATION, "sku": sku}, "viewer")

    def test_reservation_picks_a_required_needle_across_two_bins(self):
        reserved = self.prepare()
        needles = [p for p in reserved["picks"] if p["sku"] == "N-FLAT-2"]
        self.assertEqual([(p["bin"], p["units"]) for p in needles], [("BIN-NA", 1), ("BIN-NB", 1)])
        self.assertEqual(self.stock("N-FLAT-2")["eligible_totals"], {"N-FLAT-2": 2})

    def test_return_releases_count_to_its_original_bins_once(self):
        reservation = self.prepare()
        item = reservation["reservation"]["ref"]
        returned = self.call("return-kit", {"reservation": item, "reason": "Move back to partner desk"})
        self.assertEqual(returned["reservation"]["phase"], "released")
        self.assertEqual(self.stock("N-FLAT-2")["eligible_totals"], {"N-FLAT-2": 4})
        self.reject("return-kit", {"reservation": item, "reason": "Repeat return attempt"})
        track = self.call("bin-trace", {"bin": "BIN-NB"})["trail"]
        self.assertEqual([r["action"] for r in track], ["received", "picked", "returned"])

    def test_hold_reduces_eligible_units_without_erasing_physical_stock(self):
        self.call("inspect-bin", {"bin": "BIN-NB", "inspection": "held", "evidence": "QUARANTINE-1"})
        sums = self.stock("N-FLAT-2")
        self.assertEqual(sums["shelf_totals"], {"N-FLAT-2": 4})
        self.assertEqual(sums["eligible_totals"], {"N-FLAT-2": 1})
        self.assertNotIn("KIT-COTTON", {r["kit"] for r in self.shortlist()["eligible"]})

    def test_fresh_positive_inspection_can_restore_linen_stock(self):
        self.call("inspect-bin", {"bin": "BIN-H8", "inspection": "approved", "evidence": "PASS-H8"})
        terms = self.shortlist(query="linen blind hem", textile="linen")
        self.assertIn("KIT-LINEN", {r["kit"] for r in terms["eligible"]})
        self.assertEqual(self.stock("N-HOLD-8")["eligible_totals"], {"N-HOLD-8": 8})

    def test_conflicting_simultaneous_storage_claim_consumes_only_one_kit(self):
        self.call("inspect-bin", {"bin": "BIN-NA", "inspection": "held", "evidence": "CHECK-NA"})
        self.intake()
        self.gauge("MACHINE-18", revision=0)
        self.shortlist()
        self.shortlist(machine="MACHINE-18", recommendation="LOOK-B")
        self.witness()
        self.witness("BENCH-B", "LOOK-B")

        def reserve(item):
            try:
                return self.reserve(*item)["reservation"]["phase"]
            except BusinessError:
                return "blocked"

        with ThreadPoolExecutor(max_workers=2) as pool:
            replies = list(pool.map(reserve, [("RES-A", "BENCH-COTTON"), ("RES-B", "BENCH-B")]))
        self.assertEqual(sorted(replies), ["blocked", "held"])
        self.assertEqual(self.stock("N-FLAT-2")["eligible_totals"], {"N-FLAT-2": 1})

    def test_stock_hold_evidence_is_append_only_in_bin_history(self):
        self.call("inspect-bin", {"bin": "BIN-NA", "inspection": "held", "evidence": "STRIP-A1"})
        self.call("inspect-bin", {"bin": "BIN-NA", "inspection": "approved", "evidence": "STRIP-A2"})
        a = self.call("bin-trace", {"bin": "BIN-NA"})["trail"]
        self.assertEqual([row["witness"] for row in a], ["TAG-BIN-NA", "STRIP-A1", "STRIP-A2"])
