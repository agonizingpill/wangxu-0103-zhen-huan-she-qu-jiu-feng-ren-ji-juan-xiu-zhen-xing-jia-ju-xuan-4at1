"""Intake a donated machine and attest measured needle and presser interfaces."""
from dataclasses import asdict

from runtime.errors import BusinessError

from domain import repair_types as data


def workstation(conn, key):
    row = conn.execute("SELECT * FROM repair_stations WHERE code=?", (key,)).fetchone()
    if row is None:
        raise BusinessError("Repair bench not registered", 404)
    return row


def add_station(conn, body, _role):
    data.shape(body, {"station", "label", "lending_desk"})
    code = data.token(body["station"], "station")
    label = data.wording(body["label"], "label", minimum=3)
    desk = data.token(body["lending_desk"], "lending_desk")
    conn.execute("INSERT INTO repair_stations VALUES(?,?,?)", (code, label, desk))
    return dict(workstation(conn, code))


def machine(conn, code):
    row = conn.execute("SELECT * FROM donated_machines WHERE code=?", (code,)).fetchone()
    if row is None:
        raise BusinessError("Donated machine not registered", 404)
    return row


def register(conn, body, _role):
    data.shape(body, {"machine", "station", "donor_slip", "maker_stamp", "stated_model", "drive"})
    code = data.token(body["machine"], "machine")
    site = data.token(body["station"], "station")
    workstation(conn, site)
    donor = data.token(body["donor_slip"], "donor_slip")
    serial = data.wording(body["maker_stamp"], "maker_stamp")
    designation = data.wording(body["stated_model"], "stated_model")
    drive = data.choose(body["drive"], "drive", {"hand", "treadle", "domestic-motor"})
    conn.execute(
        "INSERT INTO donated_machines VALUES (?,?,?,?,?,?,'intake')",
        (code, site, donor, serial, designation, drive),
    )
    return dict(machine(conn, code))


def observed(conn, code, *, needed=True):
    row = conn.execute(
        "SELECT * FROM measured_interfaces WHERE machine=? ORDER BY revision DESC LIMIT 1",
        (code,),
    ).fetchone()
    if row is None and needed:
        raise BusinessError("Machine needs a witnessed needle and presser fitting before retrieval")
    return row


FIELDS = {"needle_system", "min_shank", "max_shank", "max_projection", "foot_mount", "max_foot_width"}


def measure(conn, body, role):
    data.shape(body, {"machine", "gauge_ticket", "expected_revision", *FIELDS})
    key = data.token(body["machine"], "machine")
    unit = machine(conn, key)
    if unit["status"] not in {"intake", "ready"}:
        raise BusinessError("An assigned or transferred repair kit freezes machine measurements")
    recorded = observed(conn, key, needed=False)
    current = recorded["revision"] if recorded is not None else 0
    requested = data.count(body["expected_revision"], "expected_revision", 0, 1_000_000)
    if requested != current:
        raise BusinessError("The bench fitted a newer measurement revision", code="stale_measurement")
    profile = data.MachineFit.parse(body)
    stamp = data.token(body["gauge_ticket"], "gauge_ticket")
    attributes = asdict(profile)
    conn.execute(
        "INSERT INTO measured_interfaces(machine,revision,needle_system,min_shank,max_shank,max_projection,"
        "foot_mount,max_foot_width,gauge_ticket,checked_by) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (key, current + 1, attributes["needle_system"], attributes["min_shank"], attributes["max_shank"],
         attributes["max_projection"], attributes["foot_mount"], attributes["max_foot_width"], stamp, role),
    )
    conn.execute("UPDATE donated_machines SET status='ready' WHERE code=?", (key,))
    return dict(observed(conn, key))


def inspect(conn, body, _role):
    data.shape(body, {"machine"})
    key = data.token(body["machine"], "machine")
    item = machine(conn, key)
    revisions = conn.execute(
        "SELECT * FROM measured_interfaces WHERE machine=? ORDER BY revision", (key,),
    ).fetchall()
    return {"machine": dict(item), "measurements": [dict(row) for row in revisions],
            "current_revision": revisions[-1]["revision"] if revisions else None}


def bench_work(conn, body, _role):
    data.shape(body, {"station"}, {"status", "limit"})
    site = data.token(body["station"], "station")
    status = body.get("status")
    if status is not None:
        status = data.choose(status, "status", {"intake", "ready", "reserved", "handed"})
    cap = data.count(body.get("limit", 20), "limit", 1, 100)
    records = conn.execute(
        "SELECT m.code,m.stated_model,m.maker_stamp,m.status,max(f.revision) AS latest_gauge "
        "FROM donated_machines m LEFT JOIN measured_interfaces f ON m.code=f.machine "
        "WHERE m.station=? AND (? IS NULL OR m.status=?) GROUP BY m.code ORDER BY m.code LIMIT ?",
        (site, status, status, cap),
    ).fetchall()
    return {"station": dict(workstation(conn, site)), "machines": [dict(row) for row in records]}
