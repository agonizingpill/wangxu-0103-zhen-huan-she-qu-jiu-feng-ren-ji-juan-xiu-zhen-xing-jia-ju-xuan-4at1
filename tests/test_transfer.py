"""Witnessed fit and physical final handoff cannot skip evidence."""
from tests import WorkshopTest


class TransferTests(WorkshopTest):
    def test_reservation_requires_a_named_fit_receipt(self):
        self.reject("reserve-kit", {"reservation": "RES-17", "bench_ticket": "UNPROVEN"})
        self.assertEqual(self.call("machine-history", {"machine": "MACHINE-17"})["machine"]["status"], "ready")

    def test_bad_physical_presser_stamp_is_not_verified(self):
        self.shortlist()
        self.reject("witness-fit", {
            "ref": "WRONG-CHECK", "recommendation": "LOOK-01", "kit": "KIT-COTTON",
            "needle_stamp": "N-FLAT-2", "foot_stamp": "F-CLIP",
        }, role="operator")
        self.assertEqual(self.witness()["foot"], "F-LOW-6")

    def test_handoff_stays_in_exact_local_desk_and_set(self):
        current = self.prepare()
        props = self.actual(current)
        self.reject("handoff-kit", {**props, "recipient_desk": "DESK-HILL"}, role="operator")
        self.reject("handoff-kit", {**props, "picks": props["picks"][:-1]}, role="operator")
        complete = self.call("handoff-kit", props, "operator")
        self.assertEqual(complete["reservation"]["phase"], "transferred")
        self.assertEqual(complete["handoff"]["recipient_desk"], "DESK-BANK")

    def test_later_quarantine_blocks_even_previously_reserved_stock(self):
        old = self.prepare()
        self.call("inspect-bin", {"bin": "BIN-NA", "inspection": "held", "evidence": "LATE-QUARANTINE"})
        self.reject("handoff-kit", self.actual(old), role="operator")
        confirmed = self.call("reservation-note", {"reservation": "RES-17"})
        self.assertEqual(confirmed["reservation"]["phase"], "held")
        self.assertIsNone(confirmed["handoff"])

    def test_new_guide_blocks_existing_reservation_release_to_visitor(self):
        current = self.prepare()
        self.call("open-guide", {"guide": "GUIDE-02", "parent": "GUIDE-01"})
        self.release_guide()
        self.reject("handoff-kit", self.actual(current), role="operator", code="stale_guide")
        returned = self.call("return-kit", {"reservation": "RES-17", "reason": "Await fit guide rereview"})
        self.assertEqual(returned["reservation"]["phase"], "released")
        self.assertEqual(self.shortlist(recommendation="LOOK-NOW")["guide"], "GUIDE-02")

    def test_handed_over_kit_cannot_return_to_available_reservation_pool(self):
        granted = self.prepare()
        last = self.call("handoff-kit", self.actual(granted), "operator")
        self.reject("return-kit", {"reservation": "RES-17", "reason": "Accidental attempted return"})
        self.assertEqual(last["handoff"]["signed_receipt"], "REPAIR-SIGN")
        self.assertEqual(self.call("machine-history", {"machine": "MACHINE-17"})["machine"]["status"], "handed")
