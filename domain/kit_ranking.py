"""Search by repair wording, physical clearance and reported fit success, then apply RRF."""
from collections import defaultdict
from dataclasses import dataclass
from hashlib import sha256
import json
import math

from runtime.dispatch import canonical
from runtime.errors import BusinessError

from domain import compatibility, donor_bench, part_store, repair_types as data


@dataclass(frozen=True)
class Recall:
    reference: str
    machine: str
    phrase: str
    textile: str
    limit: int

    @classmethod
    def parse(cls, body):
        data.shape(body, {"recommendation", "machine", "query"}, {"textile", "limit"})
        wording = data.wording(body["query"], "query", minimum=1, maximum=160)
        if not data.search_terms(wording):
            raise BusinessError("Provide an actual repair term for search", 422)
        return cls(data.token(body["recommendation"], "recommendation"), data.token(body["machine"], "machine"),
                   wording, data.choose(body.get("textile", "mixed"), "textile", set(data.Fabric)),
                   data.count(body.get("limit", 10), "limit", 1, 35))


def report_history(conn, body, _role):
    data.shape(body, {"ticket", "kit", "needle_system", "foot_mount", "textile", "threaded_ok"})
    code = data.token(body["kit"], "kit")
    row = compatibility.kit(conn, code)
    system = data.choose(body["needle_system"], "needle_system", set(data.NeedleSystem))
    mount = data.choose(body["foot_mount"], "foot_mount", set(data.FootMount))
    if (system, mount) != (row["needle_system"], row["foot_mount"]):
        raise BusinessError("Completed fitting evidence needs the actual needle system and foot mount")
    textile = data.choose(body["textile"], "textile", set(data.Fabric))
    if type(body["threaded_ok"]) is not bool:
        raise BusinessError("Completed fitting needs a definite thread test result", 422)
    ref = data.token(body["ticket"], "ticket")
    conn.execute("INSERT INTO completed_fittings VALUES (?,?,?,?,?,?)",
                 (ref, code, system, mount, textile, int(body["threaded_ok"])))
    return {"ticket": ref, "kit": code, "threaded_ok": body["threaded_ok"]}


def as_rank(pairs):
    return {code: pos for pos, (code, _) in enumerate(sorted(pairs, key=lambda item: (-item[1], item[0])), 1)}


def lexical(candidates, words):
    scores = []
    for item in candidates:
        headings = set(data.search_terms(item["heading"]))
        document = headings | set(data.search_terms(f"{item['bench_note']} {item['textile']}"))
        overlap = sum(1 + int(term in headings) for term in words if term in document)
        if overlap:
            scores.append((item["code"], overlap))
    return as_rank(scores)


def geometric(candidates, target):
    center = (target.min_shank + target.max_shank) / 2
    return as_rank((
        r["code"], 1 / (1 + abs(r["shank"] - center) / 4
                         + (target.max_projection-r["projection"]) / 15
                         + (target.max_foot_width-r["foot_width"]) / 12)
    ) for r in candidates)


def experience(conn, candidates, target, textile):
    raw = conn.execute(
        "SELECT kit,count(*) AS attempts,sum(threaded_ok) AS good FROM completed_fittings "
        "WHERE needle_system=? AND foot_mount=? AND textile=? GROUP BY kit",
        (target.needle_system, target.foot_mount, textile),
    ).fetchall()
    known = {row["kit"]: row for row in raw}
    scores = []
    for row in candidates:
        matching = known.get(row["code"])
        if matching is not None:
            frequency = (matching["good"] + 1)/(matching["attempts"] + 2)
            scores.append((row["code"], frequency * math.log1p(matching["attempts"])))
    return as_rank(scores)


def list_ranked(conn, current, specs, inventory, request):
    target = data.MachineFit.from_row(specs)
    eligible = []
    rejected = []
    for row in compatibility.entries(conn, current["code"]):
        fixed = compatibility.foreign_fit(row, target)
        need = part_store.deficits(inventory, part_store.required(row))
        if fixed or need:
            rejected.append({"kit": row["code"], "physical_mismatch": fixed, "unavailable_units": need})
        else:
            eligible.append(row)
    signals = {
        "wording": lexical(eligible, data.search_terms(request.phrase)),
        "clearance": geometric(eligible, target),
        "known_fit": experience(conn, eligible, target, request.textile),
    }
    points = defaultdict(float)
    for ranking in signals.values():
        for code, position in ranking.items():
            points[code] += 1/(12 + position)
    options = []
    for r in sorted(eligible, key=lambda kit: (-points[kit["code"]], kit["code"]))[:request.limit]:
        options.append({
            "kit": r["code"], "heading": r["heading"], "required_units": part_store.required(r),
            "rrf": round(points[r["code"]], 9),
            "routes": {name: placements[r["code"]] for name, placements in signals.items() if r["code"] in placements},
        })
    return options, rejected


def get(conn, ref):
    row = conn.execute("SELECT * FROM recommendation_notes WHERE code=?", (ref,)).fetchone()
    if row is None:
        raise BusinessError("Desk recommendation not recorded", 404)
    return row


def record(conn, body, _role):
    request = Recall.parse(body)
    checksum = sha256(canonical(body).encode()).hexdigest()
    earlier = conn.execute("SELECT * FROM recommendation_notes WHERE code=?", (request.reference,)).fetchone()
    if earlier:
        if earlier["search_fingerprint"] != checksum:
            raise BusinessError("Recommendation number already records another repair request")
        return json.loads(earlier["outcome"])
    unit = donor_bench.machine(conn, request.machine)
    if unit["status"] != "ready":
        raise BusinessError("Only a ready measured donor machine can request a kit")
    stamp = donor_bench.observed(conn, request.machine)
    current = compatibility.guide(conn)
    options, rejected = list_ranked(conn, current, stamp, part_store.free_counts(conn, unit["station"]), request)
    packet = {"recommendation": request.reference, "machine": unit["code"], "measurement": stamp["revision"],
              "guide": current["code"], "guide_fingerprint": current["fingerprint"], "query": request.phrase,
              "eligible": options, "rejected": rejected}
    conn.execute("INSERT INTO recommendation_notes VALUES (?,?,?,?,?,?,?,?)",
                 (request.reference, unit["code"], stamp["revision"], current["code"], current["fingerprint"],
                  request.phrase, checksum, canonical(packet)))
    for position, found in enumerate(options, 1):
        conn.execute("INSERT INTO recommended_kits VALUES (?,?,?,?)",
                     (request.reference, position, found["kit"], canonical(found["routes"])))
    return packet


def current_request(conn, row):
    latest = compatibility.guide(conn)
    revision = donor_bench.observed(conn, row["machine"])
    if latest["code"] != row["guide"] or latest["fingerprint"] != row["guide_fingerprint"]:
        raise BusinessError("The candidate belongs to an older fitting guide; request a current shortlist", code="stale_guide")
    if revision["revision"] != row["machine_revision"]:
        raise BusinessError("The machine was remeasured after this recommendation", code="stale_measurement")
    return revision


def inspect(conn, body, _role):
    data.shape(body, {"recommendation"})
    row = get(conn, data.token(body["recommendation"], "recommendation"))
    try:
        current_request(conn, row)
    except BusinessError as rejected:
        now_current = {"current": False, "reason": rejected.code}
    else:
        now_current = {"current": True}
    return {"record": json.loads(row["outcome"]), "usage": now_current}
