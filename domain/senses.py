"""Ambiguous repair words resolve only through meanings the bench supervisor signed."""
from dataclasses import dataclass, field
import unicodedata

from runtime.errors import BusinessError

from domain import compatibility, donor_bench, repair_types as data


def rows_for(conn, station, term):
    return conn.execute(
        "SELECT * FROM term_senses WHERE station=? AND term=? ORDER BY sense", (station, term),
    ).fetchall()


def signed(conn, station):
    return conn.execute(
        "SELECT * FROM term_senses WHERE station=? AND state='signed' ORDER BY term,sense", (station,),
    ).fetchall()


def kit_kinds(conn, station, term, sense):
    return [row["kit"] for row in conn.execute(
        "SELECT kit FROM sense_kits WHERE station=? AND term=? AND sense=? ORDER BY kit",
        (station, term, sense),
    )]


def wording_match(term, text):
    """A registered term is used where the query actually says it."""
    key = unicodedata.normalize("NFKC", term).casefold().strip()
    haystack = unicodedata.normalize("NFKC", text).casefold()
    if any(ord(char) > 127 for char in key):
        return key in haystack
    pieces = set(data.search_terms(key))
    return bool(pieces) and pieces <= set(data.search_terms(haystack))


def unique(conn, term, sense):
    found = conn.execute(
        "SELECT * FROM term_senses WHERE term=? AND sense=? AND state<>'withdrawn' ORDER BY station",
        (term, sense),
    ).fetchall()
    if len(found) > 1:
        raise BusinessError("This term and sense wording exist at more than one bench; include a station")
    return found[0] if found else None


def find(conn, station, term, sense):
    """Find a meaning; a blank station means the one bench that holds it."""
    if station is None:
        row = unique(conn, term, sense)
        if row is None:
            raise BusinessError("No meaning with that workshop signature exists", 404)
        return row
    row = conn.execute(
        "SELECT * FROM term_senses WHERE station=? AND term=? AND sense=?", (station, term, sense),
    ).fetchone()
    if row is None:
        raise BusinessError("No meaning with that workshop signature exists at this bench", 404)
    return row


def submit(conn, body, role):
    data.shape(body, {"term", "sense", "station", "definition"}, {"kits"})
    term = data.wording(unicodedata.normalize("NFKC", body["term"]), "term", minimum=1, maximum=40)
    sense = data.token(body["sense"], "sense")
    station = data.token(body["station"], "station")
    donor_bench.workstation(conn, station)
    definition = data.wording(body["definition"], "definition", minimum=3, maximum=240)
    kits = body.get("kits", [])
    if not isinstance(kits, list) or len(kits) > 20:
        raise BusinessError("Kits under a meaning must be a short list", 422)
    checked = []
    for raw in kits:
        code = data.token(raw, "kit")
        compatibility.kit(conn, code)
        if code not in checked:
            checked.append(code)
    conn.execute(
        "INSERT INTO term_senses(term,sense,station,definition,state,submitted_by) VALUES (?,?,?,?, 'draft',?)",
        (term, sense, station, definition, role),
    )
    for code in checked:
        conn.execute("INSERT INTO sense_kits VALUES (?,?,?,?)", (term, sense, station, code))
    return inspect_one(conn, station, term, sense)


def sign(conn, body, role):
    data.shape(body, {"term", "sense", "station", "slip"})
    term = data.wording(unicodedata.normalize("NFKC", body["term"]), "term", minimum=1, maximum=40)
    sense = data.token(body["sense"], "sense")
    station = data.token(body["station"], "station")
    slip = data.token(body["slip"], "slip")
    row = find(conn, station, term, sense)
    if row["state"] != "draft":
        raise BusinessError("Only an unsigned meaning can receive a supervisor signature")
    if conn.execute("SELECT 1 FROM term_senses WHERE station=? AND signature=?", (station, slip)).fetchone():
        raise BusinessError("That signed slip already covers another meaning")
    conn.execute(
        "UPDATE term_senses SET state='signed',signature=?,signed_by=? WHERE term=? AND sense=? AND station=?",
        (slip, role, term, sense, station),
    )
    return inspect_one(conn, station, term, sense)


def withdraw(conn, body, role):
    data.shape(body, {"term", "sense", "note"}, {"station"})
    term = data.wording(unicodedata.normalize("NFKC", body["term"]), "term", minimum=1, maximum=40)
    sense = data.token(body["sense"], "sense")
    station = body.get("station")
    station = data.token(station, "station") if station is not None else None
    note = data.wording(body["note"], "note", minimum=5, maximum=180)
    row = find(conn, station, term, sense)
    station = row["station"]
    if row["state"] != "signed":
        raise BusinessError("Only a supervisor-signed meaning can be withdrawn")
    conn.execute(
        "UPDATE term_senses SET state='withdrawn',withdrawn_by=?,withdrawal_note=? "
        "WHERE term=? AND sense=? AND station=?",
        (role, note, term, sense, station),
    )
    return inspect_one(conn, station, term, sense)


def inspect_one(conn, station, term, sense):
    row = find(conn, station, term, sense)
    return {"sense": dict(row), "kits": kit_kinds(conn, station, term, sense)}


def report(conn, body, _role):
    data.shape(body, {"station"}, {"term"})
    station = data.token(body["station"], "station")
    donor_bench.workstation(conn, station)
    raw = body.get("term")
    term = data.wording(raw, "term", minimum=1, maximum=40) if raw is not None else None
    records = [
        dict(row) for row in conn.execute(
            "SELECT * FROM term_senses WHERE station=? AND (? IS NULL OR term=?) ORDER BY term,sense",
            (station, term, term),
        )
    ]
    return {"station": station, "senses": records}


@dataclass
class Resolution:
    signed_terms: dict = field(default_factory=dict)
    selected: dict = field(default_factory=dict)
    allowed: set | None = None
    pending: bool = False
    refs: list = field(default_factory=list)
    collision: list = field(default_factory=list)

    def admits(self, code):
        return self.allowed is None or code in self.allowed


def resolve(conn, station, query, selections, available):
    """Return signed meanings the wording invokes and the kits they admit.

    ``available`` is the physically fitting, in-stock shortlist before wording
    ranking. A package may stay without a chosen meaning only when it is usable
    and every supervisor-signed meaning of the word accepts it.
    """
    result = Resolution()
    signed_rows = signed(conn, station)
    terms = {}
    for row in signed_rows:
        terms.setdefault(row["term"], []).append(row)
    terms = {term: rows for term, rows in terms.items() if wording_match(term, query)}
    selected = {}
    for term, sense in selections.items():
        if term not in terms:
            raise BusinessError("A chosen meaning must name a supervisor-signed word that this query says", 422)
        found = next((row for row in terms[term] if row["sense"] == sense), None)
        if found is None:
            raise BusinessError("The chosen meaning is not supervisor-signed at this bench", 409, code="sense_unavailable")
        selected[term] = found
    result.selected = selected
    allowed = None
    for term in sorted(terms):
        mapped = [(row, set(kit_kinds(conn, station, term, row["sense"]))) for row in terms[term]]
        result.signed_terms[term] = {
            "term": term,
            "signed": [{"sense": row["sense"], "definition": row["definition"],
                        "signature": row["signature"], "kits": sorted(kits)} for row, kits in mapped],
        }
        if term in selected:
            chosen = selected[term]
            for row, _ in mapped:
                if row["sense"] != chosen["sense"]:
                    result.refs.append((term, row, "considered"))
            result.refs.append((term, chosen, "selected"))
            branch = next(kits for row, kits in mapped if row["sense"] == chosen["sense"])
            reason = (f"Supervisor-signed meaning {chosen['sense']} ({chosen['signature']}) was named for "
                      "this search, so only its packages are offered")
        elif len(mapped) > 1:
            for row, _ in mapped:
                result.refs.append((term, row, "used"))
            branch = set.intersection(*(kits for _, kits in mapped)) & available
            if branch:
                reason = ("No meaning was asked for; those packages remain because every supervisor-signed "
                          "meaning of the word accepts them")
            else:
                result.pending = True
                labels = ", ".join(row["sense"] for row, _ in mapped)
                reason = (f"'{term}' has several supervisor-signed meanings ({labels}) and no package that "
                          "fits and is usable under all of them; choose one signed meaning before trial fitting")
        else:
            row, kits = mapped[0]
            result.refs.append((term, row, "used"))
            branch = kits
            reason = f"Only supervisor-signed meaning {row['sense']} ({row['signature']}) applies"
        if term in selected:
            decision = "chosen"
        elif len(mapped) > 1 and result.pending:
            decision = "ask"
        elif len(mapped) > 1:
            decision = "both"
        else:
            decision = "only"
        result.collision.append({
            "term": term, "decision": decision,
            "kits": sorted(branch if term in selected else branch & available), "reason": reason,
        })
        allowed = branch if allowed is None else allowed & branch
    result.allowed = allowed
    return result


def stale_references(conn, profile):
    """A recommendation dies as soon as any meaning it used loses its signature."""
    refs = conn.execute(
        "SELECT * FROM recommendation_sense_refs WHERE recommendation=?", (profile["code"],),
    ).fetchall()
    for ref in refs:
        row = conn.execute(
            "SELECT * FROM term_senses WHERE station=? AND term=? AND sense=?",
            (ref["station"], ref["term"], ref["sense"]),
        ).fetchone()
        if row is None or row["state"] != "signed" or row["signature"] != ref["signature"]:
            return ref
    return None


def record_refs(conn, recommendation, resolution):
    for term, row, role in resolution.refs:
        conn.execute(
            "INSERT OR IGNORE INTO recommendation_sense_refs VALUES (?,?,?,?,?,?,?)",
            (recommendation, term, row["sense"], row["station"], row["definition"], row["signature"], role),
        )


def snapshot(conn, profile):
    rows = conn.execute(
        "SELECT * FROM recommendation_sense_refs WHERE recommendation=? ORDER BY term,sense",
        (profile["code"],),
    ).fetchall()
    current = {}
    for ref in rows:
        live = conn.execute(
            "SELECT state FROM term_senses WHERE station=? AND term=? AND sense=?",
            (ref["station"], ref["term"], ref["sense"]),
        ).fetchone()
        current[(ref["term"], ref["sense"])] = live["state"] if live else "missing"
    return [
        {"term": ref["term"], "sense": ref["sense"], "definition": ref["definition"],
         "signature": ref["signature"], "role": ref["role"], "state": current[(ref["term"], ref["sense"])]}
        for ref in rows
    ]
