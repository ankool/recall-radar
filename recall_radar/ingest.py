"""Stream NHTSA flat files (zip or txt) into small typed records."""
from __future__ import annotations

import csv
import io
import sys
import zipfile
from dataclasses import dataclass
from typing import Iterator

from .layouts import COMPLAINT_FIELDS, RECALL_FIELDS
from .normalize import comp_group, model_year, month_of, norm_text

csv.field_size_limit(sys.maxsize)


@dataclass(frozen=True, slots=True)
class Complaint:
    odino: str
    make: str
    model: str
    year: int
    group: str
    month: int          # month NHTSA received it (LDATE)
    crash: bool
    fire: bool
    injured: int
    deaths: int
    compdesc: str
    narrative: str
    label: str = ""     # make and model as filed, for display


@dataclass(frozen=True, slots=True)
class Recall:
    campno: str
    make: str
    model: str
    year: int
    group: str
    month: int          # month the manufacturer's defect report was received (RCDATE)
    compname: str
    influenced_by: str
    potaff: int
    defect: str


def _open_lines(path: str) -> Iterator[str]:
    if path.lower().endswith(".zip"):
        zf = zipfile.ZipFile(path)
        names = [n for n in zf.namelist() if n.lower().endswith(".txt")]
        for name in sorted(names):
            with zf.open(name) as fh:
                yield from io.TextIOWrapper(fh, encoding="latin-1", newline="")
    else:
        with open(path, encoding="latin-1", newline="") as fh:
            yield from fh


def _rows(path: str, fields: tuple[str, ...]) -> Iterator[dict]:
    n = len(fields)
    for line in _open_lines(path):
        parts = line.rstrip("\r\n").split("\t")
        if len(parts) < 21:   # older rows can lack the fields added in 2007
            continue
        parts += [""] * (n - len(parts))
        yield dict(zip(fields, parts[:n]))


def _int(s: str) -> int:
    s = (s or "").strip()
    return int(s) if s.isdigit() else 0


def iter_complaints(path: str, *, keep_narrative: bool = False) -> Iterator[Complaint]:
    for r in _rows(path, COMPLAINT_FIELDS):
        # LDATE is when NHTSA received the complaint. DATEA (date added to file) was
        # rewritten for many records in NHTSA's May 2021 system update, so it is only a fallback.
        y = model_year(r["YEARTXT"])
        m = month_of(r["LDATE"]) or month_of(r["DATEA"])
        g = comp_group(r["COMPDESC"])
        if y is None or m is None or not r["MAKETXT"].strip():
            continue
        if r["PROD_TYPE"].strip() not in ("V", ""):
            continue   # vehicles only
        yield Complaint(r["ODINO"].strip(), norm_text(r["MAKETXT"]), norm_text(r["MODELTXT"]), y, g, m,
                        r["CRASH"].strip() == "Y", r["FIRE"].strip() == "Y",
                        _int(r["INJURED"]), _int(r["DEATHS"]), r["COMPDESC"].strip(),
                        r["CDESCR"] if keep_narrative else "",
                        f'{r["MAKETXT"].strip()}\t{r["MODELTXT"].strip()}' if keep_narrative else "")


def iter_recalls(path: str) -> Iterator[Recall]:
    for r in _rows(path, RECALL_FIELDS):
        y, m = model_year(r["YEARTXT"]), month_of(r["RCDATE"])
        if y is None or m is None or r["RCLTYPECD"].strip() not in ("V", ""):
            continue   # vehicle recalls only (not tires, equipment, child seats)
        yield Recall(r["CAMPNO"].strip(), norm_text(r["MAKETXT"]), norm_text(r["MODELTXT"]), y,
                     comp_group(r["COMPNAME"]), m, r["COMPNAME"].strip(), r["INFLUENCED_BY"].strip(),
                     _int(r["POTAFF"]), r["DESC_DEFECT"][:2000])


def check_layout(complaints: list[Complaint], recalls: list[Recall]) -> list[str]:
    """Return problems found in a parsed sample (empty list means the layout looks right)."""
    probs = []
    if complaints:
        bad_group = sum(1 for c in complaints if not c.group or len(c.group) > 60)
        if bad_group / len(complaints) > 0.05:
            probs.append(f"complaints: {bad_group}/{len(complaints)} rows have no component group")
        years = sorted(c.month // 12 for c in complaints)
        if years[len(years) // 2] < 1995:
            probs.append("complaints: median received year < 1995, DATEA column likely wrong")
    if recalls:
        bad = sum(1 for r in recalls if not r.campno or len(r.campno) > 12)
        if bad / len(recalls) > 0.05:
            probs.append(f"recalls: {bad}/{len(recalls)} rows have odd campaign numbers")
    return probs
