"""Fold values entered in the published scorecard back into the dictionaries.

The page is the record for hand-entered results; the dictionaries on disk are
not. This reads a published page's state and writes every row tagged `prev run`
into the per-baseline dictionaries, marking those entries
``source: "previous_run"`` so a carried-over score is never mistaken for one this
pipeline re-graded.

    python regrade_report/sync_dictionaries.py --from=<published page.html> [--dry-run]
"""
import argparse, csv, json, re, sys
from pathlib import Path
from collections import OrderedDict

SP = Path(__file__).resolve().parent

# row index in the page state -> dictionary file stem
BASELINE = ["gpt_axt", "deepseek_axt", "opus_axt", "gpt_axt_ss", "opus_axt_ss",
            "comet", "atlas"]

def state_from(path):
    t = Path(path).read_text()
    m = re.search(r'<script id="state" type="application/json">(.*?)</script>', t, re.S)
    if not m: sys.exit(f"no state block in {path}")
    return json.loads(m.group(1))

def _baseline():
    """The re-graded scores, as the page was first built from them.

    Detecting carried-over rows by the page's own `prev run` flag alone is
    fragile: a state written by anything other than the page's edit handler
    carries values with the flag unset, and those rows were being skipped
    silently. Divergence from this baseline is the reliable signal; the flag
    is kept as a second one.

    report_data.json only covers the trajectory re-grade; Atlas (and any other
    baseline graded outside batch_regrade.py, e.g. Comet's document re-grade) is
    re-graded straight into its own ``<stem>_dictionary.json``. Those regraded
    entries (``source`` != previous_run) are overlaid as baseline too, so a row
    the pipeline itself wrote is never mistaken for a hand-entered one.
    """
    f = SP / "report" / "report_data.json"
    if not f.is_file(): f = SP / "report_data.json"
    if not f.is_file(): return {}
    rep = json.loads(f.read_text())
    out = {}
    for task, tv in rep.items():
        for inst, iv in tv["instances"].items():
            by = {(r["obs"], r["model"]): r for r in iv["rows"]}
            for ri, key in enumerate(ROW_KEY):
                r = by.get(key)
                vals = None if r is None else [
                    (c["result"] if c else None) for c in r["cps"]]
                out[(task, int(inst), ri)] = vals
    for ri, stem in enumerate(BASELINE):
        f = SP / f"{stem}_dictionary.json"
        if not f.is_file(): continue
        try:
            tasks = json.loads(f.read_text())[stem]["tasks"]
        except Exception:
            continue
        for task, insts in tasks.items():
            for e in insts.values():
                if e.get("source") == "previous_run": continue
                key = (task, e["instance"], ri)
                if out.get(key) is None:
                    out[key] = [c.get("result") for c in e.get("checkpoints") or []]
    return out


# Additional pipeline-produced references: (task, instance, row_index) -> [checkpoint values].
# The Comet document re-grade is written to comet_regraded_dictionary.json (not
# comet_dictionary.json), so a page row matching it is pipeline output, not hand-entered.
def _extra_baseline():
    out = {}
    f = SP / "comet_regraded_dictionary.json"
    if not f.is_file(): return out
    try:
        doc = json.loads(f.read_text())
        root = doc[next(iter(doc))]
    except Exception:
        return out
    ri = BASELINE.index("comet")
    for task, insts in root.get("tasks", {}).items():
        for e in insts.values():
            if e.get("source") == "previous_run": continue
            out.setdefault((task, e["instance"], ri), []).append(
                [c.get("result") for c in e.get("checkpoints") or []])
    return out


EXTRA_BASELINE = {}


# row index -> (obs, model) as report_data.json labels them
ROW_KEY = [("final_axt","gpt"), ("final_axt","deepseek"), ("final_axt","claude"),
           ("final_axt_ss","gpt"), ("final_axt_ss","claude"),
           ("comet","comet"), ("atlas","atlas")]


def entered(state):
    """Rows carrying values that did not come from this pipeline's re-grade."""
    base = _baseline()
    out, unflagged = [], 0
    for t in state["tasks"]:
        for i in t["i"]:
            for ri, flag in enumerate(i["m"]):
                vals = i["v"][ri]
                ref = base.get((t["t"], i["n"], ri))
                # pad the reference to the current checkpoint count
                if ref is not None:
                    ref = list(ref) + [None] * (len(vals) - len(ref))
                refs = [] if ref is None else [ref]
                refs += EXTRA_BASELINE.get((t["t"], i["n"], ri), [])
                refs = [list(r) + [None] * (len(vals) - len(r)) for r in refs]
                diverged = (not refs and any(v is not None for v in vals)) or \
                           (refs and all(list(vals) != r[:len(vals)] for r in refs))
                if all(v is None for v in vals):
                    continue  # a row with no values carries nothing to sync
                if not flag and not diverged: continue
                if not flag and diverged: unflagged += 1
                cps = []
                for ci, c in enumerate(i["s"]):
                    cps.append({"cp": f"CP{c[0]}", "index": c[0], "name": c[1],
                                "result": i["v"][ri][ci], "max_points": c[2]})
                out.append({"baseline": BASELINE[ri], "task": t["t"], "family": t["f"],
                            "instance": i["n"], "checkpoints": cps,
                            "flagged": bool(flag)})
    if unflagged:
        print(f"note: {unflagged} row(s) diverge from the re-grade but carry no "
              f"'prev run' flag — treated as carried over")
    return out

def apply(rec, dry):
    f = SP / f'{rec["baseline"]}_dictionary.json'
    if not f.is_file():
        print(f"  ! {f.name} missing — skipped"); return False
    doc = json.loads(f.read_text())
    root = doc[rec["baseline"]]
    tasks = root.setdefault("tasks", {})
    slot = tasks.setdefault(rec["task"], {})
    ikey = f'instance_{rec["instance"]}'
    e = slot.get(ikey)
    got = sum(c["result"] for c in rec["checkpoints"] if c["result"] is not None)
    tot = sum(c["max_points"] for c in rec["checkpoints"])
    cps = [{**c, "fraction": (c["result"] / c["max_points"])
            if (c["result"] is not None and c["max_points"]) else None,
            # a checkpoint total carried from an earlier run says nothing about
            # which evaluator steps earned it, so the step list stays empty
            "steps": []} for c in rec["checkpoints"]]
    new = {"task": rec["task"], "family": rec["family"],
           "split": (e or {}).get("split"), "instance": rec["instance"],
           "exp_dir": None, "regrade_status": "previous_run",
           "source": "previous_run",
           "score_result": got, "score_total": tot,
           "score_fraction": (got / tot) if tot else None,
           "checkpoints": cps}
    if e: new["split"] = e.get("split") or new["split"]
    before = None if e is None else (e.get("score_result"), e.get("score_total"))
    slot[ikey] = new
    slot_sorted = OrderedDict(sorted(slot.items(), key=lambda kv: kv[1]["instance"]))
    tasks[rec["task"]] = slot_sorted
    scored = [x for v in tasks.values() for x in v.values()
              if x.get("score_fraction") is not None]
    root["n_trials"] = sum(len(v) for v in tasks.values())
    root["n_scored"] = len(scored)
    root["mean_score_fraction"] = (sum(x["score_fraction"] for x in scored) / len(scored)
                                   if scored else None)
    print(f"  {rec['baseline']:14s} {rec['task']:9s} inst {rec['instance']}: "
          f"{before or '(new)'} -> ({got}, {tot})  source=previous_run")
    if not dry: f.write_text(json.dumps(doc, indent=2))
    return True

def rewrite_csv(stem, dry):
    """Re-emit <stem>_dictionary.csv from its JSON, carrying the source column."""
    j = SP / f"{stem}_dictionary.json"
    if not j.is_file(): return
    doc = json.loads(j.read_text()); root = doc[stem]
    rows = []
    for task, insts in root["tasks"].items():
        for _, e in insts.items():
            for c in e.get("checkpoints") or []:
                rows.append([stem, root["label"], root["obs"], root["model"], task,
                             e.get("family"), e.get("split"), e["instance"], c["cp"],
                             c["name"], c["result"], c["max_points"], c.get("fraction"),
                             e["score_result"], e["score_total"], e["score_fraction"],
                             e.get("regrade_status"), e.get("source", "regraded"),
                             e.get("exp_dir")])
    if dry: return
    with open(SP / f"{stem}_dictionary.csv", "w", newline="") as fp:
        w = csv.writer(fp)
        w.writerow(["baseline","baseline_label","obs","model","task","family","split",
                    "instance","cp","checkpoint_name","cp_result","cp_max_points",
                    "cp_fraction","trial_result","trial_total","trial_fraction",
                    "regrade_status","source","exp_dir"])
        w.writerows(rows)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="src", required=True, help="published page .html")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    global EXTRA_BASELINE
    EXTRA_BASELINE = _extra_baseline()
    recs = entered(state_from(a.src))
    print(f"rows tagged 'prev run' in the page: {len(recs)}")
    if not recs: return 0
    touched = set()
    for r in recs:
        if apply(r, a.dry_run): touched.add(r["baseline"])
    for stem in touched: rewrite_csv(stem, a.dry_run)
    print(("(dry run — nothing written) " if a.dry_run else "") +
          f"dictionaries updated: {', '.join(sorted(touched))}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
