"""Review fixed needle and foot specifications in a versioned repair guide."""
from hashlib import sha256

from runtime.dispatch import canonical
from runtime.errors import BusinessError

from domain import repair_types as data


def part(conn, sku):
    row = conn.execute("SELECT * FROM repair_parts WHERE sku=?", (sku,)).fetchone()
    if row is None:
        raise BusinessError("Part SKU has no inspected type declaration", 404)
    return row


def register_part(conn, body, _role):
    data.shape(body, {"sku", "kind", "label"}, {"needle_system", "shank", "projection", "foot_mount", "foot_width"})
    key = data.token(body["sku"], "sku")
    kind = data.choose(body["kind"], "kind", {"needle", "foot"})
    label = data.wording(body["label"], "label")
    attributes = set(body) - {"sku", "kind", "label"}
    if kind == "needle":
        data.shape(dict.fromkeys(attributes), {"needle_system", "shank", "projection"})
        system = data.choose(body["needle_system"], "needle_system", set(data.NeedleSystem))
        diameter = data.count(body["shank"], "shank", 100, 300)
        length = data.count(body["projection"], "projection", 25, 65)
        physical = (system, diameter, length, None, None)
    else:
        data.shape(dict.fromkeys(attributes), {"foot_mount", "foot_width"})
        mount = data.choose(body["foot_mount"], "foot_mount", set(data.FootMount))
        width = data.count(body["foot_width"], "foot_width", 5, 25)
        physical = (None, None, None, mount, width)
    conn.execute("INSERT INTO repair_parts VALUES(?,?,?,?,?,?,?,?)", (key, kind, label, *physical))
    return dict(part(conn, key))


def kit(conn, code):
    row = conn.execute(
        "SELECT k.*,n.needle_system,n.shank,n.projection,p.foot_mount,p.foot_width "
        "FROM kit_sets k JOIN repair_parts n ON k.needle=n.sku JOIN repair_parts p ON k.foot=p.sku WHERE k.code=?",
        (code,),
    ).fetchone()
    if row is None:
        raise BusinessError("Sewing-kit specification not registered", 404)
    return row


def register_kit(conn, body, _role):
    data.shape(body, {"kit", "heading", "textile", "bench_note", "needle", "foot", "needle_units"})
    key = data.token(body["kit"], "kit")
    heading = data.wording(body["heading"], "heading", minimum=3)
    textile = data.choose(body["textile"], "textile", set(data.Fabric))
    note = data.wording(body["bench_note"], "bench_note", minimum=5, maximum=240)
    needle = data.token(body["needle"], "needle")
    foot = data.token(body["foot"], "foot")
    if part(conn, needle)["kind"] != "needle" or part(conn, foot)["kind"] != "foot":
        raise BusinessError("An actual repair set needs a needle SKU and a separate compatible presser SKU")
    quantity = data.count(body["needle_units"], "needle_units", 1, 8)
    conn.execute("INSERT INTO kit_sets VALUES(?,?,?,?,?,?,?)", (key, heading, textile, note, needle, foot, quantity))
    return dict(kit(conn, key))


def foreign_fit(row, target):
    reasons = []
    if row["needle_system"] != target.needle_system:
        reasons.append("needle_system")
    if not target.min_shank <= row["shank"] <= target.max_shank:
        reasons.append("shank_diameter")
    if row["projection"] > target.max_projection:
        reasons.append("needle_projection")
    if row["foot_mount"] != target.foot_mount:
        reasons.append("foot_mount")
    if row["foot_width"] > target.max_foot_width:
        reasons.append("foot_width")
    return reasons


def guide(conn, code=None):
    row = (
        conn.execute("SELECT * FROM compatibility_guides WHERE state='current'").fetchone() if code is None
        else conn.execute("SELECT * FROM compatibility_guides WHERE code=?", (code,)).fetchone()
    )
    if row is None:
        raise BusinessError("Approved fitting guide not found", 404)
    return row


def add_guide(conn, body, _role):
    data.shape(body, {"guide", "parent"})
    code = data.token(body["guide"], "guide")
    before = None if body["parent"] is None else data.token(body["parent"], "parent")
    live = conn.execute("SELECT code FROM compatibility_guides WHERE state='current'").fetchone()
    if before != (live[0] if live else None):
        raise BusinessError("A new workshop guide must start from the active fitting table")
    conn.execute("INSERT INTO compatibility_guides(code,parent,state) VALUES (?,?,'draft')", (code, before))
    if before is not None:
        conn.execute("INSERT INTO guide_members SELECT ?,kit FROM guide_members WHERE guide=?", (code, before))
    return dict(guide(conn, code))


def entries(conn, code):
    return [dict(kit(conn, row["kit"])) for row in conn.execute(
        "SELECT kit FROM guide_members WHERE guide=? ORDER BY kit", (code,),
    )]


def change_guide(conn, body, _role):
    data.shape(body, {"guide", "kit", "action"})
    code = data.token(body["guide"], "guide")
    part_set = data.token(body["kit"], "kit")
    action = data.choose(body["action"], "action", {"include", "exclude"})
    if guide(conn, code)["state"] != "draft":
        raise BusinessError("A signed needle-guide version is immutable")
    kit(conn, part_set)
    if action == "include":
        conn.execute("INSERT OR IGNORE INTO guide_members VALUES (?,?)", (code, part_set))
    else:
        conn.execute("DELETE FROM guide_members WHERE guide=? AND kit=?", (code, part_set))
    return {"guide": code, "kit": part_set, "action": action}


def inspect_guide(conn, body, _role):
    data.shape(body, {"guide"})
    version = guide(conn, data.token(body["guide"], "guide"))
    rows = entries(conn, version["code"])
    fingerprint = sha256(canonical(rows).encode()).hexdigest()
    return {"guide": dict(version), "sets": rows, "working_fingerprint": fingerprint}


def publish(conn, body, _role):
    data.shape(body, {"guide", "fingerprint", "slip"})
    key = data.token(body["guide"], "guide")
    stamp = data.token(body["slip"], "slip")
    record = inspect_guide(conn, {"guide": key}, _role)
    row = record["guide"]
    live = conn.execute("SELECT code FROM compatibility_guides WHERE state='current'").fetchone()
    if row["state"] != "draft" or row["parent"] != (live[0] if live else None):
        raise BusinessError("The fitting guide draft or its predecessor is stale")
    if not record["sets"] or record["working_fingerprint"] != body["fingerprint"]:
        raise BusinessError("Signed ruler sheet no longer matches this approved kit guide")
    if live:
        conn.execute("UPDATE compatibility_guides SET state='retired' WHERE code=?", (live[0],))
    conn.execute("UPDATE compatibility_guides SET state='current',signed_slip=?,fingerprint=? WHERE code=?",
                 (stamp,record["working_fingerprint"],key))
    return inspect_guide(conn, {"guide": key}, _role)
