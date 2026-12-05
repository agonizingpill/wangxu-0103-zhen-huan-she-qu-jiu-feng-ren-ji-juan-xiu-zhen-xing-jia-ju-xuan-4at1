CREATE TABLE term_senses (
    term TEXT NOT NULL,
    sense TEXT NOT NULL,
    station TEXT NOT NULL REFERENCES repair_stations(code),
    definition TEXT NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('draft','signed','withdrawn')),
    signature TEXT,
    submitted_by TEXT NOT NULL,
    signed_by TEXT,
    withdrawn_by TEXT,
    withdrawal_note TEXT,
    PRIMARY KEY(term,sense,station),
    CHECK((state='draft')=(signature IS NULL)),
    CHECK((state='draft')=(signed_by IS NULL)),
    CHECK((state='withdrawn')=(withdrawn_by IS NOT NULL)),
    CHECK((state='withdrawn')=(withdrawal_note IS NOT NULL))
);
CREATE UNIQUE INDEX signed_sense_slip ON term_senses(station, signature) WHERE signature IS NOT NULL;
CREATE INDEX signed_senses_by_station ON term_senses(station, state, term);
CREATE TABLE sense_kits (
    term TEXT NOT NULL,
    sense TEXT NOT NULL,
    station TEXT NOT NULL,
    kit TEXT NOT NULL REFERENCES kit_sets(code),
    PRIMARY KEY(term,sense,station,kit),
    FOREIGN KEY(term,sense,station) REFERENCES term_senses(term,sense,station)
);
CREATE TABLE recommendation_sense_refs (
    recommendation TEXT NOT NULL REFERENCES recommendation_notes(code),
    term TEXT NOT NULL,
    sense TEXT NOT NULL,
    station TEXT NOT NULL,
    definition TEXT NOT NULL,
    signature TEXT NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('selected','used','considered')),
    PRIMARY KEY(recommendation,term,sense),
    FOREIGN KEY(term,sense,station) REFERENCES term_senses(term,sense,station)
);
ALTER TABLE recommendation_notes ADD COLUMN pending_sense INTEGER NOT NULL DEFAULT 0
    CHECK(pending_sense IN (0,1));
