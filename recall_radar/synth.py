"""Synthetic NHTSA-format files for tests and the SIMULATED demo.

Writes complaints and recalls in the real tab-delimited layouts so the full
ingest path is exercised. Makes are fictional. Defects ramp up over months and,
most of the time, end in a recall 6 to 30 months after onset. The generator also
adds traps a naive counter falls for: popular vehicles with many complaints of
every kind, component-wide seasonal spikes, and recalls with no complaint signal.
"""
from __future__ import annotations

import math
import os
import random

from .layouts import COMPLAINT_FIELDS, RECALL_FIELDS

MAKES = ["AURELIA", "BOREAL", "CASCADE", "DRAKON", "EMBER", "FJORD", "GALE", "HALCYON"]
GROUPS = ["ENGINE", "POWER TRAIN", "SERVICE BRAKES", "STEERING", "AIR BAGS", "ELECTRICAL SYSTEM",
          "FUEL/PROPULSION SYSTEM", "SUSPENSION", "STRUCTURE", "VISIBILITY", "SEAT BELTS",
          "VEHICLE SPEED CONTROL"]
BASE_SHARE = [0.16, 0.14, 0.1, 0.07, 0.05, 0.17, 0.07, 0.06, 0.04, 0.06, 0.03, 0.05]
WORDS = {g: w for g, w in zip(GROUPS, [
    "stall idle rough knock oil", "transmission shift slip jerk gear", "brake pedal soft grinding abs",
    "steering wheel pull stiff column", "airbag light inflator deploy sensor", "battery wiring dash flicker",
    "fuel pump leak smell injector", "strut spring noise clunk", "frame rust crack weld",
    "wiper defrost windshield mirror", "belt latch buckle retract", "cruise throttle accelerate surge"])}
DEFECT_WORDS = ["harness", "connector", "corroded", "overheat", "seizure", "fracture", "valve",
                "sensor", "module", "bracket", "pinion", "bushing"]


def _poisson(rng: random.Random, lam: float) -> int:
    if lam <= 0:
        return 0
    if lam > 30:
        return max(0, int(rng.gauss(lam, math.sqrt(lam)) + .5))
    L, k, p = math.exp(-lam), 0, 1.0
    while True:
        p *= rng.random()
        if p <= L:
            return k
        k += 1


def generate(out_dir: str, *, seed: int = 7, start_year: int = 2008, end_year: int = 2024,
             n_defects: int = 140, n_makes: int = 8, models_per_make: int = 6) -> tuple[str, str, dict]:
    rng = random.Random(seed)
    os.makedirs(out_dir, exist_ok=True)
    months = list(range(start_year * 12, end_year * 12 + 12))
    vehicles = []
    for mk in MAKES[:n_makes]:
        for i in range(models_per_make):
            model = f"{mk[:2]}{i + 1}{rng.choice('XSLT')}"
            pop = rng.lognormvariate(0, 0.8)
            for y in range(start_year, end_year - 1):
                vehicles.append((mk, model, y, pop * rng.uniform(.7, 1.3)))
    defects = []
    for _ in range(n_defects):
        v = rng.choice(vehicles)
        g = rng.randrange(len(GROUPS))
        onset = rng.randrange(max(v[2] * 12, months[0]) + 6, months[-1] - 6)
        defects.append({"v": v, "g": g, "onset": onset, "peak": rng.uniform(1.5, 7.0),
                        "ramp": rng.randint(3, 14), "recall_lag": rng.randint(6, 30),
                        "recalled": rng.random() < 0.8, "word": rng.choice(DEFECT_WORDS)})
    dmap = {(d["v"][:3], d["g"]): d for d in defects}
    spikes = {(rng.randrange(len(GROUPS)), m) for m in months if rng.random() < 0.03}

    cpath, rpath = os.path.join(out_dir, "FLAT_CMPL.txt"), os.path.join(out_dir, "FLAT_RCL.txt")
    odino = 10_000_000
    with open(cpath, "w", encoding="latin-1") as fh:
        for mk, model, y, pop in vehicles:
            for m in months:
                age = (m - y * 12) / 12
                if age < 0:
                    continue
                exposure = pop * 0.35 * min(1.0, age + .3) * math.exp(-max(age - 6, 0) / 4)
                for gi, g in enumerate(GROUPS):
                    lam = exposure * BASE_SHARE[gi]
                    if (gi, m) in spikes:
                        lam *= 2.2
                    d = dmap.get(((mk, model, y), gi))
                    defect_on = bool(d) and m >= d["onset"]
                    if defect_on:
                        frac = min(1.0, (m - d["onset"] + 1) / d["ramp"])
                        end = d["onset"] + d["recall_lag"] + 8 if d["recalled"] else 10 ** 9
                        lam += d["peak"] * frac * (0.25 if m > end else 1.0)
                    for _ in range(_poisson(rng, lam)):
                        odino += 1
                        crash = defect_on and rng.random() < (0.1 if gi in (2, 3, 11) else 0.02)
                        fire = defect_on and gi in (5, 6) and rng.random() < 0.05
                        words = WORDS[g].split()
                        txt = " ".join(rng.choice(words) for _ in range(6))
                        if defect_on:
                            txt += f" the {d['word']} failed {d['word']} again"
                        if rng.random() < 0.03:
                            txt += " call me at 313-555-0142"
                        row = dict.fromkeys(COMPLAINT_FIELDS, "")
                        row.update(CMPLID=str(odino), ODINO=str(odino), MFR_NAME=f"{mk.title()} Motors (fictional)",
                                   MAKETXT=mk, MODELTXT=model, YEARTXT=str(y), CRASH="Y" if crash else "N",
                                   FIRE="Y" if fire else "N", INJURED=str(int(crash and rng.random() < .4)),
                                   DEATHS="0", COMPDESC=f"{g}:{d['word'].upper() if defect_on else 'GENERAL'}",
                                   LDATE=f"{m // 12}{m % 12 + 1:02d}{rng.randint(1, 28):02d}",
                                   DATEA="20210517", CDESCR=f"SYNTHETIC. {txt.upper()}.", CMPL_TYPE="IVOQ",
                                   PROD_TYPE="V")
                        fh.write("\t".join(row[f] for f in COMPLAINT_FIELDS) + "\n")
    camp = 0
    truth = {"defects": len(defects), "recalled": 0, "noise_recalls": 0}
    with open(rpath, "w", encoding="latin-1") as fh:
        def write(mk, model, y, g, m, influenced="MFR"):
            nonlocal camp
            camp += 1
            row = dict.fromkeys(RECALL_FIELDS, "")
            row.update(RECORD_ID=str(camp), CAMPNO=f"{m // 12 % 100:02d}V{camp:03d}000", MAKETXT=mk,
                       MODELTXT=model, YEARTXT=str(y), COMPNAME=f"{g}:SYNTHETIC", RCLTYPECD="V",
                       POTAFF=str(rng.randint(500, 400000)), INFLUENCED_BY=influenced,
                       RCDATE=f"{m // 12}{m % 12 + 1:02d}15", DESC_DEFECT="Synthetic recall for testing.")
            fh.write("\t".join(row[f] for f in RECALL_FIELDS) + "\n")
        for d in defects:
            m = d["onset"] + d["recall_lag"]
            if d["recalled"] and m <= months[-1]:
                write(*d["v"][:3], GROUPS[d["g"]], m)
                truth["recalled"] += 1
        for _ in range(n_defects // 3):     # recalls nobody complained about first
            mk, model, y, _p = rng.choice(vehicles)
            write(mk, model, y, rng.choice(GROUPS), rng.randrange(y * 12 + 12, months[-1]))
            truth["noise_recalls"] += 1
    return cpath, rpath, truth
