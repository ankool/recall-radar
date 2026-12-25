"""Column layouts of NHTSA ODI flat files (tab-delimited, no header).

Source: the layout notes NHTSA publishes beside the files,
https://static.nhtsa.gov/odi/ffdd/cmpl/CMPL.txt and .../rcl/RCL.txt.
Columns are listed up to the last one we read; trailing columns are ignored.
Verified against both layout files on 2026-12-24 (CMPL.txt last updated 2026-04-30,
RCL.txt May 2025).
``ingest.check_layout`` sanity-checks a sample so a layout change fails loudly.
"""
COMPLAINT_FIELDS = (
    "CMPLID", "ODINO", "MFR_NAME", "MAKETXT", "MODELTXT", "YEARTXT", "CRASH", "FAILDATE",
    "FIRE", "INJURED", "DEATHS", "COMPDESC", "CITY", "STATE", "VIN", "DATEA", "LDATE",
    "MILES", "OCCURENCES", "CDESCR", "CMPL_TYPE", "POLICE_RPT_YN", "PURCH_DT", "ORIG_OWNER_YN",
    "ANTI_BRAKES_YN", "CRUISE_CONT_YN", "NUM_CYLS", "DRIVE_TRAIN", "FUEL_SYS", "FUEL_TYPE",
    "TRANS_TYPE", "VEH_SPEED", "DOT", "TIRE_SIZE", "LOC_OF_TIRE", "TIRE_FAIL_TYPE",
    "ORIG_EQUIP_YN", "MANUF_DT", "SEAT_TYPE", "RESTRAINT_TYPE", "DEALER_NAME", "DEALER_TEL",
    "DEALER_CITY", "DEALER_STATE", "DEALER_ZIP", "PROD_TYPE",
)
# Fields 47-51 (repaired, medical attention, towed, incident state, operator name) are
# never read. Field 51 is a person's name, so the parser stops before it on purpose.
RECALL_FIELDS = (
    "RECORD_ID", "CAMPNO", "MAKETXT", "MODELTXT", "YEARTXT", "MFGCAMPNO", "COMPNAME",
    "MFGNAME", "BGMAN", "ENDMAN", "RCLTYPECD", "POTAFF", "ODATE", "INFLUENCED_BY",
    "MFGTXT", "RCDATE", "DATEA", "RPNO", "FMVSS", "DESC_DEFECT", "CONEQUENCE_DEFECT",
    "CORRECTIVE_ACTION",
)
