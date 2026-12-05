CREATE TABLE repair_stations (
    code TEXT PRIMARY KEY, label TEXT NOT NULL, lending_desk TEXT NOT NULL
);
CREATE TABLE donated_machines (
    code TEXT PRIMARY KEY,
    station TEXT NOT NULL REFERENCES repair_stations(code),
    donor_slip TEXT NOT NULL UNIQUE,
    maker_stamp TEXT NOT NULL,
    stated_model TEXT NOT NULL,
    drive TEXT NOT NULL CHECK(drive IN ('hand','treadle','domestic-motor')),
    status TEXT NOT NULL CHECK(status IN ('intake','ready','reserved','handed'))
);
CREATE TABLE measured_interfaces (
    machine TEXT NOT NULL REFERENCES donated_machines(code),
    revision INTEGER NOT NULL CHECK(revision>0),
    needle_system TEXT NOT NULL CHECK(needle_system IN ('flat-130','round-16','round-1738')),
    min_shank INTEGER NOT NULL CHECK(min_shank BETWEEN 100 AND 300),
    max_shank INTEGER NOT NULL CHECK(max_shank BETWEEN min_shank AND 300),
    max_projection INTEGER NOT NULL CHECK(max_projection BETWEEN 25 AND 65),
    foot_mount TEXT NOT NULL CHECK(foot_mount IN ('low-shank','high-shank','clip')),
    max_foot_width INTEGER NOT NULL CHECK(max_foot_width BETWEEN 5 AND 25),
    gauge_ticket TEXT NOT NULL UNIQUE,
    checked_by TEXT NOT NULL,
    PRIMARY KEY(machine,revision)
);

CREATE TABLE repair_parts (
    sku TEXT PRIMARY KEY,
    kind TEXT NOT NULL CHECK(kind IN ('needle','foot')),
    label TEXT NOT NULL,
    needle_system TEXT CHECK(needle_system IN ('flat-130','round-16','round-1738')),
    shank INTEGER CHECK(shank BETWEEN 100 AND 300),
    projection INTEGER CHECK(projection BETWEEN 25 AND 65),
    foot_mount TEXT CHECK(foot_mount IN ('low-shank','high-shank','clip')),
    foot_width INTEGER CHECK(foot_width BETWEEN 5 AND 25),
    CHECK((kind='needle' AND needle_system IS NOT NULL AND shank IS NOT NULL AND projection IS NOT NULL
        AND foot_mount IS NULL AND foot_width IS NULL)
        OR (kind='foot' AND foot_mount IS NOT NULL AND foot_width IS NOT NULL
            AND needle_system IS NULL AND shank IS NULL AND projection IS NULL))
);
CREATE TABLE kit_sets (
    code TEXT PRIMARY KEY,
    heading TEXT NOT NULL,
    textile TEXT NOT NULL CHECK(textile IN ('cotton','denim','linen','mixed')),
    bench_note TEXT NOT NULL,
    needle TEXT NOT NULL REFERENCES repair_parts(sku),
    foot TEXT NOT NULL REFERENCES repair_parts(sku),
    needle_units INTEGER NOT NULL CHECK(needle_units BETWEEN 1 AND 8)
);
CREATE TABLE compatibility_guides (
    code TEXT PRIMARY KEY,
    parent TEXT REFERENCES compatibility_guides(code),
    state TEXT NOT NULL CHECK(state IN ('draft','current','retired')),
    signed_slip TEXT UNIQUE,
    fingerprint TEXT,
    CHECK((state='draft')=(fingerprint IS NULL))
);
CREATE UNIQUE INDEX current_fit_guide ON compatibility_guides(state) WHERE state='current';
CREATE TABLE guide_members (
    guide TEXT NOT NULL REFERENCES compatibility_guides(code),
    kit TEXT NOT NULL REFERENCES kit_sets(code), PRIMARY KEY(guide,kit)
);
CREATE TABLE completed_fittings (
    evidence TEXT PRIMARY KEY,
    kit TEXT NOT NULL REFERENCES kit_sets(code),
    needle_system TEXT NOT NULL,
    foot_mount TEXT NOT NULL,
    textile TEXT NOT NULL,
    threaded_ok INTEGER NOT NULL CHECK(threaded_ok IN (0,1))
);
