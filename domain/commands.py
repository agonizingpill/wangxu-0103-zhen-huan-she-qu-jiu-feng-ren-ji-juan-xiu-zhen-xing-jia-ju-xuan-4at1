"""Access-controlled donor machine, fitting guide and parts transfer commands."""
from domain import compatibility, donor_bench, kit_ranking, part_store, repair_transfer, senses

ALL = {"admin", "operator", "viewer"}
STAFF = {"admin", "operator"}
ADMIN = {"admin"}
OP = {"operator"}

OPERATIONS = {
    "add-bench": (donor_bench.add_station, ADMIN),
    "accept-machine": (donor_bench.register, STAFF),
    "verify-interface": (donor_bench.measure, OP),
    "machine-history": (donor_bench.inspect, ALL),
    "bench-work": (donor_bench.bench_work, STAFF),
    "register-part": (compatibility.register_part, ADMIN),
    "register-kit": (compatibility.register_kit, ADMIN),
    "open-guide": (compatibility.add_guide, ADMIN),
    "change-guide": (compatibility.change_guide, STAFF),
    "inspect-guide": (compatibility.inspect_guide, STAFF),
    "publish-guide": (compatibility.publish, ADMIN),
    "fit-evidence": (kit_ranking.report_history, STAFF),
    "submit-sense": (senses.submit, STAFF),
    "sign-sense": (senses.sign, ADMIN),
    "withdraw-sense": (senses.withdraw, ADMIN),
    "sense-note": (senses.report, ALL),
    "receive-lot": (part_store.receive, ADMIN),
    "inspect-bin": (part_store.mark, ADMIN),
    "stock-report": (part_store.bin_report, ALL),
    "bin-trace": (part_store.trace, STAFF),
    "recommend-kit": (kit_ranking.record, ALL),
    "recommendation-note": (kit_ranking.inspect, ALL),
    "witness-fit": (repair_transfer.bench, OP),
    "reserve-kit": (repair_transfer.open_reservation, ADMIN),
    "reservation-note": (repair_transfer.inspect, ALL),
    "return-kit": (repair_transfer.cancel, ADMIN),
    "handoff-kit": (repair_transfer.receive, OP),
}

NO_REPLAY = {"machine-history", "bench-work", "inspect-guide", "stock-report", "bin-trace",
             "recommendation-note", "reservation-note", "sense-note"}
