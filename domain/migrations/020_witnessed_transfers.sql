CREATE TABLE bench_receipts (
    ref TEXT PRIMARY KEY,
    recommendation TEXT NOT NULL,
    kit TEXT NOT NULL,
    needle_stamp TEXT NOT NULL,
    foot_stamp TEXT NOT NULL,
    checked_by TEXT NOT NULL,
    UNIQUE(ref,recommendation,kit),
    UNIQUE(recommendation,kit),
    FOREIGN KEY(recommendation,kit) REFERENCES recommended_kits(recommendation,kit)
);
CREATE TABLE kit_reservations (
    ref TEXT PRIMARY KEY,
    machine TEXT NOT NULL REFERENCES donated_machines(code),
    recommendation TEXT NOT NULL,
    kit TEXT NOT NULL,
    bench_ticket TEXT NOT NULL UNIQUE,
    phase TEXT NOT NULL CHECK(phase IN ('held','released','transferred')),
    signed_by TEXT NOT NULL,
    FOREIGN KEY(bench_ticket,recommendation,kit) REFERENCES bench_receipts(ref,recommendation,kit)
);
CREATE UNIQUE INDEX active_repair_kit ON kit_reservations(machine) WHERE phase='held';
CREATE TABLE picked_parts (
    reservation TEXT NOT NULL REFERENCES kit_reservations(ref),
    bin TEXT NOT NULL REFERENCES part_lots(bin),
    units INTEGER NOT NULL CHECK(units>0),
    PRIMARY KEY(reservation,bin)
);
CREATE TABLE reservation_releases (
    reservation TEXT PRIMARY KEY REFERENCES kit_reservations(ref),
    reason TEXT NOT NULL, approved_by TEXT NOT NULL
);
CREATE TABLE repair_handoffs (
    reservation TEXT PRIMARY KEY REFERENCES kit_reservations(ref),
    signed_receipt TEXT NOT NULL UNIQUE,
    recipient_desk TEXT NOT NULL,
    checked_by TEXT NOT NULL
);
