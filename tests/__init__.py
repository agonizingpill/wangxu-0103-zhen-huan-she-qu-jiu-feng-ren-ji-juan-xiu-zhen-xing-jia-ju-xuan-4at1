"""Per-test workbench with real fixture database and command dispatcher."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from app import seed
from domain.seed import ASK, GUIDE, MACHINE, MEASURE, STATION
from runtime.dispatch import invoke
from runtime.errors import BusinessError


class WorkshopTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory(prefix="needle-station-")
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "bench.sqlite3"
        seed(self.path)

    def call(self, command, body=None, role="admin"):
        return invoke(command, {} if body is None else body, role, self.path)

    def reject(self, command, body, *, role="admin", status=409, code=None):
        with self.assertRaises(BusinessError) as caught:
            self.call(command, body, role)
        self.assertEqual(caught.exception.status, status)
        if code:
            self.assertEqual(caught.exception.code, code)
        return str(caught.exception)

    def intake(self, machine="MACHINE-18", *, station=STATION, stamp="Mesa-18"):
        return self.call("accept-machine", {
            "machine": machine, "station": station, "maker_stamp": stamp, "stated_model": "Mending series 17",
            "drive": "treadle", "donor_slip": f"DONOR-{machine}",
        }, "operator")

    def gauge(self, machine=MACHINE, revision=1, **changed):
        return self.call("verify-interface", {
            "machine": machine, "gauge_ticket": f"MEASURE-{machine}-{revision}",
            "expected_revision": revision, **MEASURE, **changed,
        }, "operator")

    def shortlist(self, **changes):
        return self.call("recommend-kit", {**ASK, **changes}, "viewer")

    def witness(self, ref="BENCH-COTTON", recommendation="LOOK-01"):
        return self.call("witness-fit", {
            "ref": ref, "recommendation": recommendation, "kit": "KIT-COTTON",
            "needle_stamp": "N-FLAT-2", "foot_stamp": "F-LOW-6",
        }, "operator")

    def reserve(self, code="RES-17", ticket="BENCH-COTTON"):
        return self.call("reserve-kit", {"reservation": code, "bench_ticket": ticket})

    def prepare(self):
        self.shortlist()
        self.witness()
        return self.reserve()

    def release_guide(self, code="GUIDE-02"):
        proof = self.call("inspect-guide", {"guide": code})
        return self.call("publish-guide", {"guide": code, "fingerprint": proof["working_fingerprint"],
                                            "slip": f"SIGN-{code}"})

    def actual(self, reservation):
        return {
            "reservation": reservation["reservation"]["ref"], "signed_receipt": "REPAIR-SIGN",
            "recipient_desk": "DESK-BANK",
            "picks": [{"bin": row["bin"], "units": row["units"]} for row in reservation["picks"]],
        }
