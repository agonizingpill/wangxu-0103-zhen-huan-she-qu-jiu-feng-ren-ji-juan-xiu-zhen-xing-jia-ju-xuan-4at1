CREATE TABLE part_lots (
    bin TEXT PRIMARY KEY,
    station TEXT NOT NULL REFERENCES repair_stations(code),
    sku TEXT NOT NULL REFERENCES repair_parts(sku),
    usable INTEGER NOT NULL CHECK(usable BETWEEN 0 AND 10000),
    inspection TEXT NOT NULL CHECK(inspection IN ('approved','held')),
    evidence TEXT NOT NULL UNIQUE
);
CREATE INDEX station_stock_by_sku ON part_lots(station,sku,inspection,bin);
CREATE TABLE recommendation_notes (
    code TEXT PRIMARY KEY,
    machine TEXT NOT NULL REFERENCES donated_machines(code),
    machine_revision INTEGER NOT NULL,
    guide TEXT NOT NULL REFERENCES compatibility_guides(code),
    guide_fingerprint TEXT NOT NULL CHECK(length(guide_fingerprint)=64),
    query TEXT NOT NULL,
    search_fingerprint TEXT NOT NULL CHECK(length(search_fingerprint)=64),
    outcome TEXT NOT NULL,
    FOREIGN KEY(machine,machine_revision) REFERENCES measured_interfaces(machine,revision)
);
CREATE TABLE recommended_kits (
    recommendation TEXT NOT NULL REFERENCES recommendation_notes(code),
    position INTEGER NOT NULL CHECK(position>0),
    kit TEXT NOT NULL REFERENCES kit_sets(code),
    route_evidence TEXT NOT NULL,
    PRIMARY KEY(recommendation,kit),
    UNIQUE(recommendation,position)
);
CREATE TABLE lot_history (
    event INTEGER PRIMARY KEY,
    bin TEXT NOT NULL REFERENCES part_lots(bin),
    action TEXT NOT NULL CHECK(action IN ('received','held','approved','picked','returned')),
    units INTEGER NOT NULL CHECK(units>=0),
    witness TEXT NOT NULL,
    actor TEXT NOT NULL
);
CREATE UNIQUE INDEX one_inspection_evidence ON lot_history(witness) WHERE action IN ('received','held','approved');
