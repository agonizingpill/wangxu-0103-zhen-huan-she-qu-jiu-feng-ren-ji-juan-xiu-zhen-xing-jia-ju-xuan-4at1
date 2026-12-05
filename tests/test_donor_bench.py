"""Physical equipment intake precedes recommendation and handoff."""
from tests import WorkshopTest, MACHINE, MEASURE, STATION


class DonorBenchTests(WorkshopTest):
    def test_same_model_label_needs_actual_clamp_evidence(self):
        created = self.intake()
        self.assertEqual(created["status"], "intake")
        self.reject("recommend-kit", {"recommendation": "NOFIT-01", "machine": "MACHINE-18", "query": "cotton"},
                    role="viewer")
        reading = self.gauge("MACHINE-18", revision=0)
        self.assertEqual(reading["revision"], 1)
        self.assertEqual(self.shortlist(machine="MACHINE-18")["measurement"], 1)

    def test_interface_reread_is_versioned_and_invalidates_shortlist(self):
        self.shortlist()
        latest = self.gauge(max_projection=37)
        self.assertEqual(latest["revision"], 2)
        old = self.call("recommendation-note", {"recommendation": "LOOK-01"}, "viewer")
        self.assertEqual(old["usage"], {"current": False, "reason": "stale_measurement"})
        self.assertEqual(self.shortlist(recommendation="LOOK-02")["measurement"], 2)

    def test_stale_gauge_quote_does_not_change_current_dimension(self):
        self.gauge(max_foot_width=8)
        body = {**MEASURE, "machine": MACHINE, "gauge_ticket": "GAUGE-NEW2", "expected_revision": 1}
        self.reject("verify-interface", body, role="operator", code="stale_measurement")
        records = self.call("machine-history", {"machine": MACHINE}, "viewer")["measurements"]
        self.assertEqual([row["max_foot_width"] for row in records], [9, 8])

    def test_reversed_clamp_tolerance_invalid_data(self):
        body = {**MEASURE, "machine": MACHINE, "gauge_ticket": "GAUGE-X", "expected_revision": 1,
                "min_shank": 230, "max_shank": 215}
        self.reject("verify-interface", body, role="operator", status=422)
        self.assertEqual(self.call("machine-history", {"machine": MACHINE})["current_revision"], 1)

    def test_gauge_is_frozen_when_actual_stock_is_held(self):
        self.prepare()
        evidence = {**MEASURE, "machine": MACHINE, "gauge_ticket": "GAUGE-OTHER", "expected_revision": 1}
        self.reject("verify-interface", evidence, role="operator")
        ready = self.call("bench-work", {"station": STATION, "status": "reserved"}, "operator")
        self.assertEqual(ready["machines"][0]["code"], MACHINE)

    def test_unknown_bench_cannot_bind_new_equipment(self):
        self.reject("accept-machine", {
            "machine": "MACHINE-2A", "station": "UNKNOWN-BENCH", "donor_slip": "DONOR-X",
            "maker_stamp": "Mesa-18", "stated_model": "Bench series", "drive": "hand",
        }, role="operator", status=404)
