"""Compute headline stats for the regrade report."""
import json, subprocess
from pathlib import Path
from collections import defaultdict, Counter

SP = Path(__file__).resolve().parent
OUT = SP / "report"; OUT.mkdir(exist_ok=True)
REPO = Path("/Users/farhanishmam/GitHub Projects/BrowserGym-Knows")
def _baseline_dir():
    """Pre-regrade task_info files, unpacked from the shipped tarball if needed."""
    d = SP / "backup_pre_regrade"
    if d.is_dir(): return d
    tar = SP / "pre_regrade_scores_backup.tar.gz"
    if not tar.is_file(): return d
    import tarfile, tempfile
    cache = Path(tempfile.gettempdir()) / "knows_pre_regrade_baseline"
    if not (cache / "backup_pre_regrade").is_dir():
        cache.mkdir(parents=True, exist_ok=True)
        with tarfile.open(tar) as tf: tf.extractall(cache)
    return cache / "backup_pre_regrade"


BK = _baseline_dir()

OBS_ORDER = ["final_axt", "final_axt_ss", "comet"]
MODEL_ORDER = ["gpt", "deepseek", "claude", "comet"]
# Rows shown in the report. DeepSeek AXT+SS is excluded on request; its trials
# still count toward the old-vs-new totals and stay in the CSV/JSON exports.
ROW_ORDER = [("final_axt", "gpt"), ("final_axt", "deepseek"), ("final_axt", "claude"),
             ("final_axt_ss", "gpt"), ("final_axt_ss", "claude"),
             ("comet", "comet"), ("atlas", "atlas")]
def _rank(k): return ROW_ORDER.index(k)
OBS_LABEL = {"final_axt": "AXT", "final_axt_ss": "AXT + SS", "comet": "AI Browser",
             "atlas": "AI Browser"}
MODEL_LABEL = {"gpt": "GPT-5.5", "deepseek": "DeepSeek", "claude": "Opus-4.7",
               "comet": "Comet", "atlas": "Atlas"}

def main():
    man = json.loads((SP / "manifest.json").read_text())
    prog = {}
    for l in (SP / "progress.jsonl").read_text().splitlines():
        if l.strip():
            r = json.loads(l); prog[r["exp_dir"]] = r
    trials = json.loads((OUT / "scores_by_trial.json").read_text())

    # --- coverage ---
    # progress.jsonl also holds the superseded runs graded for the best-of
    # comparison; coverage must describe the reported cells only
    reported = {m["exp_dir"] for m in man}
    n_ok = sum(1 for e in reported if prog.get(e, {}).get("status") == "ok")
    n_fail = sum(1 for e in reported if prog.get(e, {}).get("status") == "fail")

    # --- per obs/model rollup (re-graded only, comet separately) ---
    agg = defaultdict(lambda: [0, 0, 0, 0])   # pts, max, n_graded, n_cells
    for t in trials:
        k = (t["obs"], t["model"])
        agg[k][3] += 1
        if t["total_result"] is None: continue
        agg[k][0] += t["total_result"]; agg[k][1] += t["total_points"]; agg[k][2] += 1
    rollup = []
    for k in sorted([k for k in agg if k in ROW_ORDER], key=_rank):
        p, m, n, cells = agg[k]
        rollup.append({"obs": k[0], "obs_label": OBS_LABEL[k[0]], "model": k[1],
                       "model_label": MODEL_LABEL[k[1]], "points": p, "max": m,
                       "pct": (p / m) if m else 0.0, "n_graded": n, "n_cells": cells,
                       "stale": k[0] == "comet", "partial": k[0] == "atlas"})

    # --- per-family rollup for re-graded agents ---
    fam = defaultdict(lambda: defaultdict(lambda: [0, 0]))
    for t in trials:
        if t["obs"] == "comet" or t["total_result"] is None: continue
        fam[t["family"]][(t["obs"], t["model"])][0] += t["total_result"]
        fam[t["family"]][(t["obs"], t["model"])][1] += t["total_points"]
    fam_out = {f: {f"{OBS_LABEL[o]}|{MODEL_LABEL[m]}": {"points": v[0], "max": v[1],
                   "pct": (v[0] / v[1]) if v[1] else 0}
                   for (o, m), v in d.items()} for f, d in fam.items()}

    # --- old vs new ---
    same = chg = newly = 0; to = tn = mo = mn = 0
    swings = []
    for m in man:
        np_ = REPO / "results" / m["exp_dir"] / "task_info.json"
        op = BK / m["exp_dir"] / "task_info.json"
        if not np_.exists() or not op.exists(): continue
        n = json.loads(np_.read_text()); o = json.loads(op.read_text())
        nr, nt = n.get("eval.score_result"), n.get("eval.score_total")
        orr, ot = o.get("eval.score_result"), o.get("eval.score_total")
        if nr is None: continue
        if orr is None: newly += 1; tn += nr; mn += nt; continue
        to += orr; mo += ot; tn += nr; mn += nt
        if (nr, nt) == (orr, ot): same += 1
        else:
            chg += 1
            swings.append({"exp": m["exp_dir"], "old": f"{orr}/{ot}", "new": f"{nr}/{nt}",
                           "delta": (nr/nt if nt else 0) - (orr/ot if ot else 0),
                           "task": m["split"], "model": m["model"], "obs": m["obs"],
                           "instance": m["instance"]})
    swings.sort(key=lambda s: -abs(s["delta"]))

    # --- evaluator step categories ---
    cat = Counter(); err_split = Counter(); tot_steps = 0
    for m in man:
        p = REPO / "results" / m["exp_dir"] / "task_info.json"
        if not p.exists(): continue
        ti = json.loads(p.read_text())
        for cp in ti.get("checkpoints") or []:
            for s in cp.get("steps") or []:
                cat[s.get("category")] += 1; tot_steps += 1
                if s.get("category") == "execution_error":
                    err_split[m["split"]] += 1

    commit = subprocess.run(["git", "log", "-1", "--format=%h %s"],
                            cwd=REPO / "browsergym" / "knows",
                            capture_output=True, text=True).stdout.strip()

    ungradable = [{"exp": r["exp_dir"], "why": r["error"][:160]}
                  for r in prog.values() if r["status"] == "fail"]

    n_empty = sum(1 for t in trials if t.get("doc_state") == "empty")
    n_multi = sum(1 for m in man if m.get("n_candidates", 1) > 1)
    n_switched = sum(1 for m in man if m.get("n_candidates", 1) > 1
                     and m["exp_dir"] != sorted(m.get("considered", [m["exp_dir"]]))[-1])
    stats = {"n_manifest": len(man), "n_ok": n_ok, "n_fail": n_fail, "n_empty": n_empty,
             "n_multi": n_multi, "n_switched": n_switched,
             "rollup": rollup, "family": fam_out,
             "old_vs_new": {"same": same, "changed": chg, "newly_graded": newly,
                            "old_pts": to, "old_max": mo, "new_pts": tn, "new_max": mn,
                            "old_pct": (to/mo) if mo else 0, "new_pct": (tn/mn) if mn else 0},
             "top_swings": swings[:14],
             "categories": [{"name": str(k), "n": v, "pct": v/tot_steps}
                            for k, v in cat.most_common()],
             "err_by_split": err_split.most_common(10),
             "total_steps": tot_steps, "evaluator_commit": commit,
             "ungradable": ungradable}
    (OUT / "run_stats.json").write_text(json.dumps(stats, indent=2))
    print(json.dumps({k: v for k, v in stats.items()
                      if k in ("n_manifest","n_ok","n_fail","old_vs_new","evaluator_commit")}, indent=2))
    print("\nrollup:")
    for r in rollup:
        print(f"  {r['obs_label']:11s} {r['model_label']:9s} {r['points']:6d}/{r['max']:6d} "
              f"{r['pct']:6.1%}  graded={r['n_graded']}/{r['n_cells']}{'  [stale]' if r['stale'] else ''}")

if __name__ == "__main__":
    main()
