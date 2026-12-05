"""Search by repair wording, physical clearance and reported fit success, then apply RRF."""
from collections import defaultdict
from dataclasses import dataclass
from hashlib import sha256
import json
import math

from runtime.dispatch import canonical
from runtime.errors import BusinessError

from domain import compatibility, donor_bench, part_store, repair_types as data, senses


@dataclass(frozen=True)
class Recall:
    reference: str
    machine: str
    phrase: str
    textile: str
    limit: int
    meanings: dict

    @classmethod
    def parse(cls, body):
        data.shape(body, {"recommendation", "machine", "query"}, {"textile", "limit", "meanings"})
        wording = data.wording(body["query"], "query", minimum=1, maximum=160)
        if not data.search_terms(wording):
            raise BusinessError("Provide an actual repair term for search", 422)
        chosen = body.get("meanings", {})
        if not isinstance(chosen, dict) or not all(
            isinstance(key, str) and isinstance(value, str) for key, value in chosen.items()
        ):
            raise BusinessError("Meanings must map a repair term to one supervisor-signed sense", 422)
        return cls(data.token(body["recommendation"], "recommendation"), data.token(body["machine"], "machine"),
                   wording, data.choose(body.get("textile", "mixed"), "textile", set(data.Fabric)),
                   data.count(body.get("limit", 10), "limit", 1, 35), chosen)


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


def guarded(conn, current, specs, inventory):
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
    return eligible, rejected


def rank(conn, candidates, specs, request, meanings):
    target = data.MachineFit.from_row(specs)
    admissible = [row for row in candidates if meanings.admits(row["code"])]
    excluded = [] if meanings.pending else [row["code"] for row in candidates if not meanings.admits(row["code"])]
    signals = {
        "wording": lexical(admissible, data.search_terms(request.phrase)),
        "clearance": geometric(admissible, target),
        "known_fit": experience(conn, admissible, target, request.textile),
    }
    points = defaultdict(float)
    for ranking in signals.values():
        for code, position in ranking.items():
            points[code] += 1/(12 + position)
    options = []
    for r in sorted(admissible, key=lambda kit: (-points[kit["code"]], kit["code"]))[:request.limit]:
        options.append({
            "kit": r["code"], "heading": r["heading"], "required_units": part_store.required(r),
            "rrf": round(points[r["code"]], 9),
            "routes": {name: placements[r["code"]] for name, placements in signals.items() if r["code"] in placements},
        })
    return options, excluded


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
    candidates, rejected = guarded(conn, current, stamp, part_store.free_counts(conn, unit["station"]))
    meanings = senses.resolve(conn, unit["station"], request.phrase, request.meanings,
                              {row["code"] for row in candidates})
    options, excluded = rank(conn, candidates, stamp, request, meanings)
    packet = {"recommendation": request.reference, "machine": unit["code"], "measurement": stamp["revision"],
              "guide": current["code"], "guide_fingerprint": current["fingerprint"], "query": request.phrase,
              "meanings": meanings.signed_terms,
              "sense_filter": {"admit": sorted(meanings.allowed) if meanings.allowed is not None else None,
                               "excluded": excluded},
              "meaning_decisions": meanings.collision, "pending_meaning": meanings.pending,
              "eligible": options, "rejected": rejected}
    conn.execute("INSERT INTO recommendation_notes VALUES (?,?,?,?,?,?,?,?,?)",
                 (request.reference, unit["code"], stamp["revision"], current["code"], current["fingerprint"],
                  request.phrase, checksum, canonical(packet), int(meanings.pending)))
    for position, found in enumerate(options, 1):
        conn.execute("INSERT INTO recommended_kits VALUES (?,?,?,?)",
                     (request.reference, position, found["kit"], canonical(found["routes"])))
    senses.record_refs(conn, request.reference, meanings)
    return packet


def current_request(conn, row):
    latest = compatibility.guide(conn)
    revision = donor_bench.observed(conn, row["machine"])
    if latest["code"] != row["guide"] or latest["fingerprint"] != row["guide_fingerprint"]:
        raise BusinessError("The candidate belongs to an older fitting guide; request a current shortlist", code="stale_guide")
    if revision["revision"] != row["machine_revision"]:
        raise BusinessError("The machine was remeasured after this recommendation", code="stale_measurement")
    dropped = senses.stale_references(conn, row)
    if dropped is not None:
        raise BusinessError(
            f"The recommendation cites '{dropped['term']}' meaning {dropped['sense']} under signature "
            f"{dropped['signature']}, which no longer stands; search again",
            code="stale_sense",
        )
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
    return {"record": json.loads(row["outcome"]), "usage": now_current,
            "meanings": senses.snapshot(conn, row)}
