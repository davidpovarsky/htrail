#!/usr/bin/env python3
"""Acquire a fixed new cohort's public metadata; no classifier import or call."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import acquire_fifth80_public as prior

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--protocol", type=Path, required=True)
    parser.add_argument("--prior-index", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--protocol-sha", required=True)
    parser.add_argument("--prior-sha", required=True)
    parser.add_argument("--phase", choices=("discover", "fetch"), required=True)
    parser.add_argument("--fetch-plan", type=Path)
    parser.add_argument("--maximum-new-seeds", type=int, default=0)
    args = parser.parse_args()
    if prior.sha(args.protocol.read_bytes()) != args.protocol_sha:
        raise ValueError("sampling-protocol-changed")
    if prior.sha(args.prior_index.read_bytes()) != args.prior_sha:
        raise ValueError("prior-source-index-changed")
    protocol = json.loads(args.protocol.read_text())
    if protocol["stage"] != "sampling-protocol-frozen-before-acquisition-and-prediction":
        raise ValueError("not-a-frozen-protocol")
    if protocol["actual_candidate_model_predictions_on_new_sources"] != 0:
        raise ValueError("new-cohort-already-observed")
    if sum(s["n"] for s in protocol["strata"] if s["expected"] == "allow") != 40:
        raise ValueError("allow-allocation")
    if sum(s["n"] for s in protocol["strata"] if s["expected"] == "block") != 40:
        raise ValueError("block-allocation")
    if sum(len(s["primary_seeds"]) + len(s["reserve_seeds"]) for s in protocol["strata"]) != 102:
        raise ValueError("seed-membership")
    if prior.LIMIT != protocol["rules"]["max_payload_bytes"] or prior.ONE != protocol["rules"]["max_asset_bytes"]:
        raise ValueError("acquisition-budget-mismatch")
    prior.PROTOCOL_SHA = args.protocol_sha
    prior.PRIOR_SHA = args.prior_sha
    prior.UA = "PurelineQualityValidation/20261202 (+https://github.com/davidpovarsky/htrail; public-source study)"
    args.out.mkdir(parents=True, exist_ok=True)
    for name in ("metadata", "assets", "asset-receipts"):
        (args.out / name).mkdir(exist_ok=True)
    acquisition = prior.Acquisition(args.out)
    if args.phase == "discover":
        prior.discover(acquisition, protocol, args.maximum_new_seeds)
    else:
        if args.fetch_plan is None:
            raise ValueError("missing-explicit-fetch-plan")
        prior.fetch_selected(acquisition, json.loads(args.fetch_plan.read_text()),
                             json.loads(args.prior_index.read_text()))

if __name__ == "__main__":
    main()
