"""Keep inspected physical part bins, quantities, and their pick/return trail."""
from collections import defaultdict

from runtime.errors import BusinessError

from domain import compatibility, donor_bench, repair_types as data


def lot(conn, key):
    row = conn.execute("SELECT * FROM part_lots WHERE bin=?", (key,)).fetchone()
    if row is None:
        raise BusinessError("Physical parts bin not listed", 404)
    return row


def event(conn, bin_code, kind, units, witness, actor):
    conn.execute(
        "INSERT INTO lot_history(bin,action,units,witness,actor) VALUES (?,?,?,?,?)",
        (bin_code, kind, units, witness, actor),
    )


def receive(conn, body, role):
    data.shape(body, {"bin", "station", "sku", "usable", "inspection", "evidence"})
    key = data.token(body["bin"], "bin")
    station = data.token(body["station"], "station")
    sku = data.token(body["sku"], "sku")
    donor_bench.workstation(conn, station)
    compatibility.part(conn, sku)
    usable = data.count(body["usable"], "usable", 1, 10_000)
    inspected = data.choose(body["inspection"], "inspection", {"approved", "held"})
    witness = data.token(body["evidence"], "evidence")
    conn.execute("INSERT INTO part_lots VALUES(?,?,?,?,?,?)", (key, station, sku, usable, inspected, witness))
    event(conn, key, "received", usable, witness, role)
    return dict(lot(conn, key))


def mark(conn, body, role):
    data.shape(body, {"bin", "inspection", "evidence"})
    code = data.token(body["bin"], "bin")
    row = lot(conn, code)
    state = data.choose(body["inspection"], "inspection", {"approved", "held"})
    if state == row["inspection"]:
        raise BusinessError("The part lot already has that inspection disposition")
    proof = data.token(body["evidence"], "evidence")
    conn.execute("UPDATE part_lots SET inspection=?,evidence=? WHERE bin=?", (state, proof, code))
    event(conn, code, state, row["usable"], proof, role)
    return dict(lot(conn, code))


def required(set_row):
    return {set_row["needle"]: set_row["needle_units"], set_row["foot"]: 1}


def free_counts(conn, station):
    return {
        row["sku"]: row["units"] for row in conn.execute(
            "SELECT sku,sum(usable) AS units FROM part_lots WHERE station=? AND inspection='approved' GROUP BY sku",
            (station,),
        )
    }


def deficits(available, needed):
    return {sku: need - available.get(sku, 0) for sku, need in needed.items() if need > available.get(sku, 0)}


def pick(conn, reservation, station, needed, role):
    for sku, quantity in sorted(needed.items()):
        pool = conn.execute(
            "SELECT bin,usable FROM part_lots WHERE station=? AND sku=? AND usable>0 AND inspection='approved' "
            "ORDER BY usable,bin", (station, sku),
        ).fetchall()
        remaining = quantity
        for location in pool:
            amount = min(location["usable"], remaining)
            conn.execute("UPDATE part_lots SET usable=usable-? WHERE bin=?", (amount, location["bin"]))
            conn.execute("INSERT INTO picked_parts VALUES (?, ?, ?)", (reservation, location["bin"], amount))
            event(conn, location["bin"], "picked", amount, reservation, role)
            remaining -= amount
            if not remaining:
                break
        if remaining:
            raise BusinessError("Inspected bin quantities fell short of the kit prescription")


def list_picks(conn, reservation):
    return [dict(row) for row in conn.execute(
        "SELECT p.bin,p.units,l.sku,l.station,l.inspection FROM picked_parts p JOIN part_lots l USING(bin) "
        "WHERE p.reservation=? ORDER BY l.sku,p.bin", (reservation,),
    )]


def restore(conn, reservation, role):
    pieces = list_picks(conn, reservation)
    for pick_row in pieces:
        conn.execute("UPDATE part_lots SET usable=usable+? WHERE bin=?", (pick_row["units"], pick_row["bin"]))
        event(conn, pick_row["bin"], "returned", pick_row["units"], reservation, role)
    return pieces


def bin_report(conn, body, _role):
    data.shape(body, {"station"}, {"sku"})
    workshop = data.token(body["station"], "station")
    donor_bench.workstation(conn, workshop)
    raw = body.get("sku")
    sku = data.token(raw, "sku") if raw is not None else None
    records = [
        dict(row) for row in conn.execute(
            "SELECT * FROM part_lots WHERE station=? AND (? IS NULL OR sku=?) ORDER BY sku,bin",
            (workshop, sku, sku),
        )
    ]
    all_units = defaultdict(int)
    approved = defaultdict(int)
    for entry in records:
        all_units[entry["sku"]] += entry["usable"]
        if entry["inspection"] == "approved":
            approved[entry["sku"]] += entry["usable"]
    return {"station": workshop, "lots": records, "shelf_totals": dict(all_units), "eligible_totals": dict(approved)}


def trace(conn, body, _role):
    data.shape(body, {"bin"})
    code = data.token(body["bin"], "bin")
    rows = conn.execute("SELECT * FROM lot_history WHERE bin=? ORDER BY event", (code,)).fetchall()
    return {"bin": dict(lot(conn, code)), "trail": [dict(row) for row in rows]}
