"""Witness selected physical kit, increment part custody, and acknowledge the receiving desk."""
from runtime.errors import BusinessError

from domain import compatibility, donor_bench, kit_ranking, part_store, repair_types as data


def bench(conn, body, role):
    data.shape(body, {"ref", "recommendation", "kit", "needle_stamp", "foot_stamp"})
    ref = data.token(body["ref"], "ref")
    shortlist = data.token(body["recommendation"], "recommendation")
    chosen = data.token(body["kit"], "kit")
    profile = kit_ranking.get(conn, shortlist)
    kit_ranking.current_request(conn, profile)
    if donor_bench.machine(conn, profile["machine"])["status"] != "ready":
        raise BusinessError("Confirm the actual presser and needle before acquiring stock")
    if profile["pending_sense"]:
        raise BusinessError("A shortlist with unresolved meanings cannot be proved for trial fitting", code="sense_required")
    permitted = conn.execute("SELECT 1 FROM recommended_kits WHERE recommendation=? AND kit=?",
                             (shortlist, chosen)).fetchone()
    if permitted is None:
        raise BusinessError("Witnessed kit was not an eligible current recommendation")
    kit = compatibility.kit(conn, chosen)
    if (body["needle_stamp"], body["foot_stamp"]) != (kit["needle"], kit["foot"]):
        raise BusinessError("Bench stamp readings must match both actual physical parts")
    conn.execute("INSERT INTO bench_receipts VALUES(?,?,?,?,?,?)",
                 (ref, shortlist, chosen, kit["needle"], kit["foot"], role))
    return {"ref": ref, "recommendation": shortlist, "kit": chosen, "needle": kit["needle"], "foot": kit["foot"]}


def load(conn, ref):
    row = conn.execute("SELECT * FROM kit_reservations WHERE ref=?", (ref,)).fetchone()
    if row is None:
        raise BusinessError("Repair reservation not recorded", 404)
    return row


def open_reservation(conn, body, role):
    data.shape(body, {"reservation", "bench_ticket"})
    key = data.token(body["reservation"], "reservation")
    witness = data.token(body["bench_ticket"], "bench_ticket")
    checked = conn.execute("SELECT * FROM bench_receipts WHERE ref=?", (witness,)).fetchone()
    if checked is None or checked["checked_by"] == role:
        raise BusinessError("Reserve from an independent, physically verified bench witness")
    profile = kit_ranking.get(conn, checked["recommendation"])
    kit_ranking.current_request(conn, profile)
    unit = donor_bench.machine(conn, profile["machine"])
    if unit["status"] != "ready":
        raise BusinessError("This donor machine already has a reserved or issued repair kit")
    if profile["pending_sense"]:
        raise BusinessError("A pending-meaning shortlist cannot be reserved from the bench", code="sense_required")
    set_row = compatibility.kit(conn, checked["kit"])
    required = part_store.required(set_row)
    if part_store.deficits(part_store.free_counts(conn, unit["station"]), required):
        raise BusinessError("Previously recommended parts are no longer in approved stock")
    conn.execute(
        "INSERT INTO kit_reservations VALUES(?,?,?,?,?,'held',?)",
        (key, unit["code"], profile["code"], set_row["code"], witness, role),
    )
    part_store.pick(conn, key, unit["station"], required, role)
    conn.execute("UPDATE donated_machines SET status='reserved' WHERE code=?", (unit["code"],))
    return inspect(conn, {"reservation": key}, role)


def inspect(conn, body, _role):
    data.shape(body, {"reservation"})
    key = data.token(body["reservation"], "reservation")
    row = load(conn, key)
    guidance = kit_ranking.get(conn, row["recommendation"])
    actual = conn.execute("SELECT * FROM repair_handoffs WHERE reservation=?", (key,)).fetchone()
    return {
        "reservation": dict(row), "picks": part_store.list_picks(conn, key),
        "fitting_guide": guidance["guide"], "machine_revision": guidance["machine_revision"],
        "handoff": dict(actual) if actual else None,
    }


def cancel(conn, body, role):
    data.shape(body, {"reservation", "reason"})
    key = data.token(body["reservation"], "reservation")
    note = data.wording(body["reason"], "reason", minimum=5, maximum=180)
    row = load(conn, key)
    if row["phase"] != "held":
        raise BusinessError("Only held stock can be returned to its original bins")
    part_store.restore(conn, key, role)
    conn.execute("UPDATE kit_reservations SET phase='released' WHERE ref=?", (key,))
    conn.execute("UPDATE donated_machines SET status='ready' WHERE code=?", (row["machine"],))
    conn.execute("INSERT INTO reservation_releases VALUES(?,?,?)", (key, note, role))
    return inspect(conn, {"reservation": key}, role)


def receive(conn, body, role):
    data.shape(body, {"reservation", "signed_receipt", "recipient_desk", "picks"})
    key = data.token(body["reservation"], "reservation")
    receipt = data.token(body["signed_receipt"], "signed_receipt")
    desk = data.token(body["recipient_desk"], "recipient_desk")
    row = load(conn, key)
    if row["phase"] != "held":
        raise BusinessError("Only an outstanding reservation can be physically handed to the lending desk")
    kit_ranking.current_request(conn, kit_ranking.get(conn, row["recommendation"]))
    unit = donor_bench.machine(conn, row["machine"])
    destination = donor_bench.workstation(conn, unit["station"])
    if destination["lending_desk"] != desk:
        raise BusinessError("Receive the kit at the assigned lending desk")
    sealed = part_store.list_picks(conn, key)
    if any(piece["inspection"] != "approved" for piece in sealed):
        raise BusinessError("A physically reserved lot is now held for reinspection")
    supplied = body["picks"]
    if not isinstance(supplied, list) or not 1 <= len(supplied) <= 30:
        raise BusinessError("Witness the exact list of bins and quantities", 422)
    observed = {}
    for piece in supplied:
        if not isinstance(piece, dict):
            raise BusinessError("Each pick needs its own bin and count", 422)
        data.shape(piece, {"bin", "units"})
        bin_ref = data.token(piece["bin"], "bin")
        if bin_ref in observed:
            raise BusinessError("A bin cannot be counted twice in a physical handoff")
        observed[bin_ref] = data.count(piece["units"], "units", 1, 20)
    if observed != {piece["bin"]: piece["units"] for piece in sealed}:
        raise BusinessError("Witnessed bins and quantities do not match the reserved set")
    conn.execute("INSERT INTO repair_handoffs VALUES(?,?,?,?)", (key, receipt, desk, role))
    conn.execute("UPDATE kit_reservations SET phase='transferred' WHERE ref=?", (key,))
    conn.execute("UPDATE donated_machines SET status='handed' WHERE code=?", (row["machine"],))
    return inspect(conn, {"reservation": key}, role)
