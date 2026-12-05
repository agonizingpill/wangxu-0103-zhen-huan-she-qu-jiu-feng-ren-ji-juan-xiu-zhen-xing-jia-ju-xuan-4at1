"""Ambiguous repair words resolve only through meanings the bench supervisor signed."""
from tests import WorkshopTest, MACHINE, STATION


class SenseTests(WorkshopTest):
    def submit(self, sense, definition, kits, *, term="小脚", station=STATION, role="operator"):
        return self.call("submit-sense", {
            "term": term, "sense": sense, "station": station, "definition": definition, "kits": kits,
        }, role)

    def sign(self, sense, slip, *, term="小脚", station=STATION, role="admin"):
        return self.call("sign-sense", {
            "term": term, "sense": sense, "station": station, "slip": slip,
        }, role)

    def withdraw(self, sense, note="Supervisor voided this reading", *, term="小脚", station=STATION):
        return self.call("withdraw-sense", {
            "term": term, "sense": sense, "station": station, "note": note,
        }, "admin")

    def choose(self, sense, reference="SENSE-01", *, term="小脚", query="小脚", station=None):
        return self.call("recommend-kit", {
            "recommendation": reference, "machine": MACHINE, "query": query,
            "meanings": {term: sense},
        }, "viewer")

    def two_readings(self, *, narrow=("KIT-COTTON",), rolled=("KIT-DENIM",)):
        self.submit("NARROW-EDGE", "窄边压脚", list(narrow))
        self.submit("ROLLED-EDGE", "卷边压脚", list(rolled))
        self.sign("NARROW-EDGE", "SUP-A1")
        self.sign("ROLLED-EDGE", "SUP-B2")

    def test_two_signed_readings_of_one_word_are_both_searchable(self):
        self.two_readings()
        narrow = self.choose("NARROW-EDGE")
        rolled = self.choose("ROLLED-EDGE", "SENSE-02")
        self.assertEqual([row["kit"] for row in narrow["eligible"]], ["KIT-COTTON"])
        self.assertEqual([row["kit"] for row in rolled["eligible"]], ["KIT-DENIM"])
        self.assertEqual(narrow["meanings"]["小脚"]["signed"][0]["signature"], "SUP-A1")
        self.assertEqual(narrow["meanings"]["小脚"]["signed"][1]["signature"], "SUP-B2")

    def test_submission_needs_a_real_bench_and_kit(self):
        self.reject("submit-sense", {
            "term": "小脚", "sense": "NARROW-EDGE", "station": "UNKNOWN-BENCH", "definition": "窄边压脚",
        }, role="operator", status=404)
        self.reject("submit-sense", {
            "term": "小脚", "sense": "NARROW-EDGE", "station": STATION, "definition": "窄边压脚",
            "kits": ["KIT-NOT-MADE"],
        }, role="operator", status=404)

    def test_choice_keeps_only_the_named_meaning_of_the_word(self):
        self.two_readings()
        narrow = self.choose("NARROW-EDGE")
        self.assertEqual(narrow["sense_filter"], {"admit": ["KIT-COTTON"], "excluded": ["KIT-DENIM"]})
        self.assertEqual(narrow["meaning_decisions"][0]["decision"], "chosen")

    def test_other_bench_query_word_unaffected_by_local_sense(self):
        self.two_readings()
        plain = self.shortlist(query="cotton narrow hems")
        self.assertEqual(plain["meanings"], {})
        self.assertEqual(plain["meaning_decisions"], [])
        self.assertFalse(plain["pending_meaning"])
        self.assertEqual(plain["eligible"][0]["kit"], "KIT-COTTON")

    def test_unsigned_reading_cannot_be_searched_or_chosen(self):
        self.two_readings()
        self.submit("LOOSE-EDGE", "第三份未签释义", ["KIT-COTTON"])
        self.reject("recommend-kit", {
            "recommendation": "SENSE-03", "machine": MACHINE, "query": "小脚", "meanings": {"小脚": "LOOSE-EDGE"},
        }, role="viewer", code="sense_unavailable")
        unseen = self.shortlist(query="小脚")
        self.assertNotIn("LOOSE-EDGE", {row["sense"] for row in unseen["meanings"]["小脚"]["signed"]})

    def test_no_choice_and_no_shared_package_asks_instead_of_guessing(self):
        self.two_readings()
        pending = self.call("recommend-kit", {"recommendation": "SENSE-01", "machine": MACHINE, "query": "小脚"},
                            "viewer")
        self.assertTrue(pending["pending_meaning"])
        self.assertEqual(pending["eligible"], [])
        self.assertEqual(pending["sense_filter"]["excluded"], [])
        decision = pending["meaning_decisions"][0]
        self.assertEqual(decision["decision"], "ask")
        self.assertEqual(decision["kits"], [])

    def test_pending_shortlist_refuses_trial_fitting(self):
        self.two_readings()
        self.call("recommend-kit", {"recommendation": "SENSE-01", "machine": MACHINE, "query": "小脚"}, "viewer")
        self.reject("witness-fit", {
            "ref": "BENCH-AMBIGUOUS", "recommendation": "SENSE-01", "kit": "KIT-COTTON",
            "needle_stamp": "N-FLAT-2", "foot_stamp": "F-LOW-6",
        }, role="operator", code="sense_required")

    def test_unselected_shortlist_keeps_only_packages_every_reading_accepts(self):
        self.two_readings(narrow=("KIT-COTTON",), rolled=("KIT-COTTON",))
        both = self.call("recommend-kit", {"recommendation": "SENSE-01", "machine": MACHINE, "query": "小脚"},
                         "viewer")
        self.assertFalse(both["pending_meaning"])
        self.assertEqual([row["kit"] for row in both["eligible"]], ["KIT-COTTON"])
        self.assertEqual(both["meaning_decisions"][0]["decision"], "both")
        witnessed = self.call("witness-fit", {
            "ref": "BENCH-SHARED", "recommendation": "SENSE-01", "kit": "KIT-COTTON",
            "needle_stamp": "N-FLAT-2", "foot_stamp": "F-LOW-6",
        }, "operator")
        self.assertEqual(witnessed["kit"], "KIT-COTTON")

    def test_withdrawn_signature_kills_recommendations_that_used_it(self):
        self.two_readings()
        chosen = self.choose("NARROW-EDGE")
        self.assertEqual(chosen["recommendation"], "SENSE-01")
        cited = self.call("recommendation-note", {"recommendation": "SENSE-01"}, "viewer")
        self.assertEqual(cited["usage"], {"current": True})
        self.withdraw("NARROW-EDGE")
        after = self.call("recommendation-note", {"recommendation": "SENSE-01"}, "viewer")
        self.assertEqual(after["usage"], {"current": False, "reason": "stale_sense"})
        old = next(row for row in after["meanings"] if row["sense"] == "NARROW-EDGE")
        self.assertEqual(old["signature"], "SUP-A1")
        self.assertEqual(old["definition"], "窄边压脚")
        self.assertEqual(old["state"], "withdrawn")
        self.reject("witness-fit", {
            "ref": "BENCH-LATE", "recommendation": "SENSE-01", "kit": "KIT-COTTON",
            "needle_stamp": "N-FLAT-2", "foot_stamp": "F-LOW-6",
        }, role="operator", code="stale_sense")

    def test_withdrawal_leaves_other_signed_reading_as_the_only_search_target(self):
        self.two_readings()
        self.withdraw("NARROW-EDGE")
        later = self.shortlist(query="小脚", recommendation="SENSE-02")
        self.assertEqual([row["kit"] for row in later["eligible"]], ["KIT-DENIM"])
        self.assertEqual(later["meaning_decisions"][0]["decision"], "only")
        self.assertEqual([row["sense"] for row in later["meanings"]["小脚"]["signed"]], ["ROLLED-EDGE"])

    def test_meanings_belong_to_the_bench_that_signed_them(self):
        self.submit("NARROW-EDGE", "窄边压脚", ["KIT-COTTON"], station="HILL-BENCH")
        self.sign("NARROW-EDGE", "HILL-S1", station="HILL-BENCH")
        self.submit("ROLLED-EDGE", "卷边压脚", ["KIT-DENIM"])
        self.sign("ROLLED-EDGE", "SUP-B2")
        local = self.shortlist(query="小脚")
        self.assertEqual([row["sense"] for row in local["meanings"]["小脚"]["signed"]], ["ROLLED-EDGE"])
        self.assertEqual(local["meaning_decisions"][0]["decision"], "only")
        report = self.call("sense-note", {"station": STATION}, "viewer")
        self.assertNotIn("HILL-S1", {row["signature"] for row in report["senses"]})
        hill = self.call("sense-note", {"station": "HILL-BENCH"}, "viewer")
        self.assertEqual([row["signature"] for row in hill["senses"]], ["HILL-S1"])
