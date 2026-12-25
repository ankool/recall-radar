# Data provenance

| Source | File | Publisher | Licence | Refresh |
|---|---|---|---|---|
| Owner complaints | `https://static.nhtsa.gov/odi/ffdd/cmpl/FLAT_CMPL.zip` (layout `CMPL.txt`) | NHTSA Office of Defects Investigation | US government work, public domain | NHTSA updates daily; we pull monthly |
| Recalls to 2009 | `https://static.nhtsa.gov/odi/ffdd/rcl/FLAT_RCL_PRE_2010.zip` | NHTSA ODI | public domain | monthly |
| Recalls 2010 on | `https://static.nhtsa.gov/odi/ffdd/rcl/FLAT_RCL_POST_2010.zip` | NHTSA ODI | public domain | monthly |

**Fields used.** Complaints: ODI number, make, model, model year, component, received date (`LDATE`; `DATEA`
was rewritten in May 2021 and is not used), crash/fire/injury/death flags, narrative (redacted, briefs only),
product type (vehicles only). Recalls: campaign number, make, model, year, component, report received date.
**Never read**: the vehicle-operator name field and any other personal field.

**Checks on every run.** File layout is checked against the published field count; component names are mapped
to one taxonomy shared by complaints and recalls; the run records row counts and first/last month.

**Customer data.** The API's portfolio check takes make, model and year (and an optional reference the caller
chooses). Request bodies are not stored; the audit log keeps path, status, caller key hash and timing only.
