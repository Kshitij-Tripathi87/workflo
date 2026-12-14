"""Emit the planning register from the immutable PR 139 documents. No execution status inferred."""

import csv
import re
import subprocess
import sys

PLAN = "9bc1c74fd09a58d2e364275d503b8af1888f1cf0"

# Phase prerequisites for acceptance, not a ban on independent implementation.
# Regression scopes are intentionally broader than individual unit tests.
SCOPES = [
    ("", "CON"),
    ("P0", "CON RUN EVD POL"),
    ("P1", "IAM TEN PRJ"),
    ("P1 P2", "PRJ SRC POL"),
    ("P1 P2 P3", "RUN RNR"),
    ("P4", "SBX"),
    ("P3 P4 P5", "TST SRC"),
    ("P4 P5 P6", "EVD REC"),
    ("P1 P4 P6 P7", "WF ORC AGT"),
    ("P7 P8", "DEC INTEL"),
    ("P2 P7 P8", "MEM"),
    ("P2 P3 P6 P7 P9", "ENV"),
    ("P2 P4 P7 P8 P9 P10 P11", "WEB"),
    ("P1 P4 P6 P7", "CLI DESK"),
    ("P2 P3 P7 P11", "INTG"),
    ("P4 P8 P9", "BUD"),
    ("P2 P5 P7 P8 P11 P12 P13 P14 P15", "OPS TEN"),
    ("P0 P12 P13 P16", "REL"),
]

# Narrow the first source acquisition work packages without losing connector cases.
SOURCE = {
    "P3.1": "PRJ SRC-001 SRC-003",
    "P3.2": "SRC-005 SRC-006 SRC-007 INTG-001",
    "P3.3": "SRC-001 SRC-002 SRC-003 SRC-004 SRC-012",
    "P3.4": "SRC-002 SRC-008 SRC-013",
    "P3.5": "SRC-009 SRC-010 SRC-011 SBX-018",
    "P3.6": "SRC-002 SRC-003 SRC-004 SRC-005 SRC-012 SRC-013",
    "P3.7": "SRC-004 SRC-012 EVD-001",
    "P3.8": "SRC-006 SRC-007 SRC-014 INTG-003 INTG-004",
}


def read(path):
    return subprocess.check_output(
        ["git", "show", f"{PLAN}:docs/{path}"], encoding="utf-8"
    )


def build(plan, catalogue, trace):
    ids = re.findall(r"^\| ([A-Z]+-\d{3}) \|", catalogue, re.MULTILINE)
    cases = {case for case in ids if not case.startswith("FX-")}
    features = re.findall(r"^\| (F-\d+) \|[^|]+\|([^|]+)\|", trace, re.MULTILINE)
    if len(ids) != len(set(ids)) or len(cases) != 259 or len(ids) != 282:
        raise ValueError("Unexpected catalogue count or duplicate identifier")
    if len(features) != 22 or len(dict(features)) != 22:
        raise ValueError("Expected 22 distinct features")
    sections = re.split(r"^### P(\d+) — .*?$", plan, flags=re.MULTILINE)
    if list(map(int, sections[1::2])) != list(range(len(SCOPES))):
        raise ValueError("Unexpected phase ordering")
    rows = []
    covered = set()
    for number, (dependencies, scope) in enumerate(SCOPES):
        phase = f"P{number}"
        body = sections[2 * number + 2].split("Work:", 1)[-1].split("Exit:", 1)[0]
        tasks = re.findall(
            r"^- (P[0-9]+\.[0-9]+ .+)$" if number else r"^- (.+)$", body, re.MULTILINE
        )
        features_in_phase = [
            key for key, phases in features if phase in re.findall(r"P\d+", phases)
        ]
        for index, line in enumerate(tasks, 1):
            key = f"{phase}.{index}"
            if number and not line.startswith(key + " "):
                raise ValueError(f"Missing or misordered work package {key}")
            tests = set()
            for selector in SOURCE.get(key, scope).split():
                matches = {
                    c for c in cases if c == selector or c.startswith(selector + "-")
                }
                if not matches:
                    raise ValueError(f"Unknown test selector {selector}")
                tests.update(matches)
            covered.update(tests)
            rows.append(
                [
                    key,
                    line.removeprefix(key + " "),
                    dependencies,
                    " ".join(features_in_phase) if number else "ALL",
                    " ".join(sorted(tests)),
                ]
            )
    if len(rows) != 167 or covered != cases:
        raise ValueError(
            f"Unexpected task count or missing cases {sorted(cases - covered)}"
        )
    return rows


if __name__ == "__main__":
    rows = build(
        read("engineering/WORKFLO-IMPLEMENTATION-PLAN-V2.md"),
        read("quality/WORKFLO-TEST-CASE-CATALOG-V1.md"),
        read("quality/WORKFLO-TRACEABILITY-INDEX.md"),
    )
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(
        [
            "task",
            "work",
            "acceptance_dependencies",
            "phase_features",
            "regression_scope",
        ]
    )
    writer.writerows(rows)
