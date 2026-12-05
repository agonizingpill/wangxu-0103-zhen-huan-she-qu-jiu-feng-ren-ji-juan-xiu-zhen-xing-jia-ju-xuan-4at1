"""Seed a repair workshop with fit guides, part lots and real workbench examples."""
from runtime.errors import BusinessError
from domain import compatibility, donor_bench, kit_ranking, part_store, repair_transfer

GUIDE = "GUIDE-01"
STATION = "BANK-BENCH"
MACHINE = "MACHINE-17"

MEASURE = {
    "needle_system": "flat-130", "min_shank": 188, "max_shank": 209, "max_projection": 40,
    "foot_mount": "low-shank", "max_foot_width": 9,
}
ASK = {"recommendation": "LOOK-01", "machine": MACHINE, "query": "cotton narrow hems", "textile": "cotton"}


def new_machine(conn, code, desk=STATION):
    donor_bench.register(conn, {
        "machine": code, "station": desk, "donor_slip": f"DONOR-{code}",
        "maker_stamp": "Mesa-17", "stated_model": "Mending series 17", "drive": "treadle",
    }, "operator")
    donor_bench.measure(conn, {
        "machine": code, "gauge_ticket": f"GAUGE-{code}", "expected_revision": 0, **MEASURE,
    }, "operator")


def initial_parts(conn):
    for sku, name, system, shank, projection in (
        ("N-FLAT-2", "size 2 universal needle", "flat-130", 201, 35),
        ("N-FLAT-4", "size 4 denim needle", "flat-130", 198, 38),
        ("N-ROUND-2", "round needle with same quoted model", "round-16", 199, 34),
        ("N-HOLD-8", "plain linen needle", "flat-130", 199, 38),
    ):
        compatibility.register_part(conn, {"sku": sku, "label": name, "kind": "needle",
                                           "needle_system": system, "shank": shank, "projection": projection}, "admin")
    for sku, label, mount, size in (
        ("F-LOW-6", "narrow presser", "low-shank", 6),
        ("F-LOW-9", "wide edge presser", "low-shank", 9),
        ("F-CLIP", "clip foot", "clip", 6),
    ):
        compatibility.register_part(conn, {"sku": sku, "label": label, "kind": "foot",
                                           "foot_mount": mount, "foot_width": size}, "admin")


def initial_sets(conn):
    plans = (
        ("KIT-COTTON", "Cotton narrow hems", "cotton", "Close repair on folded hems", "N-FLAT-2", "F-LOW-6"),
        ("KIT-DENIM", "Denim reinforcement", "denim", "Heavy fabric broad pressing", "N-FLAT-4", "F-LOW-9"),
        ("KIT-ROUND", "Cotton narrow hems workshop", "cotton", "Older stamped name but round needle", "N-ROUND-2", "F-LOW-6"),
        ("KIT-CLIP", "Cotton learner kit", "cotton", "Quick clip-type presser", "N-FLAT-2", "F-CLIP"),
        ("KIT-LINEN", "Linen blind hem", "linen", "Fine blind stitching", "N-HOLD-8", "F-LOW-6"),
    )
    compatibility.add_guide(conn, {"guide": GUIDE, "parent": None}, "admin")
    for code, label, cloth, note, needle, foot in plans:
        compatibility.register_kit(conn, {
            "kit": code,"heading": label,"textile": cloth,"bench_note": note,
            "needle": needle,"foot": foot,"needle_units": 2,
        }, "admin")
        compatibility.change_guide(conn, {"guide": GUIDE, "kit": code, "action": "include"}, "operator")
    check = compatibility.inspect_guide(conn, {"guide": GUIDE}, "admin")
    compatibility.publish(conn, {"guide": GUIDE, "fingerprint": check["working_fingerprint"], "slip": "RULER-SIGN"}, "admin")


def initial_lots(conn):
    for code, sku, amount, accepted, station in (
        ("BIN-NA", "N-FLAT-2", 1, True, STATION), ("BIN-NB", "N-FLAT-2", 3, True, STATION),
        ("BIN-N4", "N-FLAT-4", 4, True, STATION), ("BIN-NR", "N-ROUND-2", 5, True, STATION),
        ("BIN-H8", "N-HOLD-8", 8, False, STATION), ("BIN-FA", "F-LOW-6", 2, True, STATION),
        ("BIN-F9", "F-LOW-9", 3, True, STATION), ("BIN-FC", "F-CLIP", 3, True, STATION),
        ("BIN-REMOTE", "N-HOLD-8", 12, True, "HILL-BENCH"),
    ):
        part_store.receive(conn, {"bin":code,"station":station,"sku":sku,"usable":amount,
                                  "inspection":"approved" if accepted else "held","evidence":f"TAG-{code}"}, "admin")


def seed(conn):
    if not conn.execute("SELECT 1 FROM compatibility_guides WHERE code=?", (GUIDE,)).fetchone():
        donor_bench.add_station(conn, {"station":STATION,"label":"Bank community repair corner","lending_desk":"DESK-BANK"}, "admin")
        donor_bench.add_station(conn, {"station":"HILL-BENCH","label":"Hill workshop","lending_desk":"DESK-HILL"}, "admin")
        new_machine(conn, MACHINE)
        initial_parts(conn)
        initial_sets(conn)
        initial_lots(conn)
        for ordinal, (kit, textile, passed) in enumerate(
            (("KIT-COTTON", "cotton", True), ("KIT-COTTON", "cotton", True), ("KIT-COTTON", "cotton", False),
             ("KIT-DENIM", "cotton", False), ("KIT-DENIM", "denim", True), ("KIT-DENIM", "denim", True)),
            1,
        ):
            kit_ranking.report_history(conn, {"ticket":f"THREAD-{ordinal}","kit":kit, "needle_system":"flat-130",
                                              "foot_mount":"low-shank","textile":textile,"threaded_ok":passed}, "operator")
    return {"initial_guide": GUIDE}


def demo(conn):
    options = kit_ranking.record(conn, ASK, "viewer")
    picked = options["eligible"][0]["kit"]
    try:
        repair_transfer.bench(conn, {"ref":"NO-WITNESS","recommendation":"LOOK-01","kit":"KIT-ROUND",
                                     "needle_stamp":"N-ROUND-2","foot_stamp":"F-LOW-6"}, "operator")
    except BusinessError as rejected:
        hold = str(rejected)
    else:
        raise RuntimeError("Incompatible round-shank kit escaped its clamp")
    mark = repair_transfer.bench(conn, {"ref":"FIT-YES","recommendation":"LOOK-01","kit":picked,
                                      "needle_stamp":"N-FLAT-2","foot_stamp":"F-LOW-6"}, "operator")
    boxes = repair_transfer.open_reservation(conn, {"reservation":"HOLD-17","bench_ticket":mark["ref"]}, "admin")
    done = repair_transfer.receive(conn, {"reservation":"HOLD-17","signed_receipt":"HAND-17",
                                         "recipient_desk":"DESK-BANK","picks":[
                                             {"bin":pick["bin"],"units":pick["units"]} for pick in boxes["picks"]
                                         ]}, "operator")
    return {"recommended": picked, "active_guide": options["guide"], "measure_revision": options["measurement"],
            "foreign_needle_rejected": hold, "bins": done["picks"], "receipt": done["handoff"]["signed_receipt"]}
