import argparse
import json
import os
import sys

from agent_harness import Badge

from .pipeline import run
from .synth import generate


def main(argv=None):
    ap = argparse.ArgumentParser(prog="recall_radar", description="Recall Radar pipeline")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="run on NHTSA flat files (FLAT_CMPL.zip, FLAT_RCL_*.zip)")
    r.add_argument("--complaints", required=True)
    r.add_argument("--recalls", required=True, nargs="+")
    r.add_argument("--out", default="site/data")
    r.add_argument("--llm", action="store_true", help="write briefs with Claude (needs credentials)")
    r.add_argument("--k", type=int, default=20, help="alerts per month per method")
    s = sub.add_parser("demo", help="run on synthetic data (all figures SIMULATED)")
    s.add_argument("--out", default="site/data")
    s.add_argument("--work", default="data/synthetic")
    a = ap.parse_args(argv)
    if a.cmd == "run":
        res = run(a.complaints, a.recalls, a.out, badge=Badge.MEASURED, source="NHTSA ODI flat files",
                  k_per_month=a.k, use_llm=a.llm)
    else:
        c, rc, truth = generate(a.work)
        res = run(c, rc, a.out, badge=Badge.SIMULATED, source="Synthetic data (fictional makes)",
                  train_from=2008, test_start=2016, k_per_month=4)
    sc = res["scorecard"]
    keys = ("alerts", "precision", "coverage", "median_lead_months")
    print(json.dumps({"params": res["params"], **{n: {k: v[k] for k in keys} for n, v in sc.items()},
                      "lift": res["lift"], "briefs": res["brief_stats"]}, indent=1))


if __name__ == "__main__":
    sys.exit(main())
