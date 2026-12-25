import re

_NON_ALNUM = re.compile(r"[^A-Z0-9]+")
# NHTSA renamed some top-level component groups over the years (complaints moved to
# the new names around 2003-2012, recalls kept many old ones). Map both to one name so
# a complaint and a recall about the same part meet. Checked against the full files.
CANONICAL = {
    "ENGINE AND ENGINE COOLING": "ENGINE",
    "SERVICE BRAKES, HYDRAULIC": "SERVICE BRAKES", "SERVICE BRAKES, AIR": "SERVICE BRAKES",
    "SERVICE BRAKES, ELECTRIC": "SERVICE BRAKES", "SERVICE BRAKES, HYDRAULIC; AUTOHOLD BRAKE SYSTEM": "SERVICE BRAKES",
    "FUEL SYSTEM, GASOLINE": "FUEL/PROPULSION SYSTEM", "FUEL SYSTEM, DIESEL": "FUEL/PROPULSION SYSTEM",
    "FUEL SYSTEM, OTHER": "FUEL/PROPULSION SYSTEM", "HYBRID PROPULSION SYSTEM": "FUEL/PROPULSION SYSTEM",
    "VISIBILITY/WIPER": "VISIBILITY",
    "ELECTRONIC STABILITY CONTROL": "ELECTRONIC STABILITY CONTROL (ESC)",
    "COMMUNICATIONS": "COMMUNICATION",
}
# Groups that carry no defect signal for a vehicle, or are child seats and equipment.
EXCLUDED_GROUPS = {"", "UNKNOWN OR OTHER", "OTHER", "OTHER/I AM NOT SURE", "OTHER/UNKNOWN", "NONE",
                   "EQUIPMENT", "EQUIPMENT ADAPTIVE/MOBILITY", "CHILD SEAT", "CARRY HANDLE, SHELL, BASE",
                   "CHEST CLIP, BUCKLE, HARNESS", "INSERT, PADDING", "TETHER, LOWER ANCHOR (ON CAR SEAT OR VEHICLE)",
                   "I SUSPECT THE CAR SEAT IS COUNTERFEIT", "TRAILER HARDWARE", "FIRERELATED", "ROLLOVER"}


def norm_text(s: str) -> str:
    return _NON_ALNUM.sub("", (s or "").upper())


def comp_group(compdesc: str) -> str:
    """Top level of NHTSA's component taxonomy, e.g. 'AIR BAGS:FRONTAL:...' -> 'AIR BAGS'."""
    g = (compdesc or "").split(":", 1)[0].strip().upper()
    return CANONICAL.get(g, g)


def month_of(yyyymmdd: str) -> int | None:
    """'20190314' -> months since year 0 (2019*12+2). None when unparseable."""
    s = (yyyymmdd or "").strip()
    if len(s) < 6 or not s[:6].isdigit():
        return None
    y, m = int(s[:4]), int(s[4:6])
    if not (1966 <= y <= 2100 and 1 <= m <= 12):
        return None
    return y * 12 + (m - 1)


def month_label(m: int) -> str:
    return f"{m // 12:04d}-{m % 12 + 1:02d}"


def model_year(s: str) -> int | None:
    s = (s or "").strip()
    if s.isdigit() and 1950 <= int(s) <= 2100:
        return int(s)
    return None
