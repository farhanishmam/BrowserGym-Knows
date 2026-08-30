"""Build per task/instance/model/checkpoint pivot tables from aggregated scores."""
import json, sys
from pathlib import Path
from collections import OrderedDict, defaultdict

SP = Path(__file__).resolve().parent
OUT = SP / "report"

OBS_ORDER = ["final_axt", "final_axt_ss", "comet", "atlas"]
# Explicit row order for the scorecard. DeepSeek AXT+SS is deliberately absent:
# it is excluded from the report even though it still has 12 graded trials, which
# remain in scores_by_checkpoint.csv / scores_by_trial.json.
ROW_ORDER = [("final_axt", "gpt"), ("final_axt", "deepseek"), ("final_axt", "claude"),
             ("final_axt_ss", "gpt"), ("final_axt_ss", "claude"),
             ("comet", "comet"), ("atlas", "atlas")]
OBS_LABEL = {"final_axt": "AXT", "final_axt_ss": "AXT + SS", "comet": "AI Browser",
             "atlas": "AI Browser"}
MODEL_ORDER = ["gpt", "deepseek", "claude", "gemini", "comet", "atlas"]
MODEL_LABEL = {"gpt": "GPT-5.5", "deepseek": "DeepSeek", "claude": "Opus-4.7",
               "gemini": "Gemini-3.1", "comet": "Comet", "atlas": "Atlas"}
FAM_ORDER = {"docs": 0, "sheets": 1, "slides": 2}

def build():
    trials = json.loads((OUT / "scores_by_trial.json").read_text())
    # index: task -> instance -> (obs, model) -> trial
    idx = defaultdict(lambda: defaultdict(dict))
    meta = {}
    for t in trials:
        cell = idx[t["task"]][t["instance"]]
        key = (t["obs"], t["model"])
        prev = cell.get(key)
        # a successfully re-graded trial always wins over a failed one
        if prev is not None and prev.get("total_result") is not None and t.get("total_result") is None:
            continue
        cell[key] = t
        meta[t["task"]] = (t["family"], t["task_num"], t["split"])

    tasks = sorted(meta, key=lambda k: (FAM_ORDER.get(meta[k][0], 9), meta[k][1]))
    report = OrderedDict()
    for task in tasks:
        fam, num, split = meta[task]
        insts = OrderedDict()
        for inst in sorted(idx[task]):
            cell = idx[task][inst]
            # canonical checkpoint schema: prefer a re-graded trial, else comet
            schema = None
            for key in sorted(cell, key=lambda k: OBS_ORDER.index(k[0])):
                t = cell[key]
                if t["checkpoints"] and t["obs"] != "comet":
                    schema = [(c["index"], c["name"], c["total"]) for c in t["checkpoints"]]; break
            if schema is None:
                for key in cell:
                    t = cell[key]
                    if t["checkpoints"]:
                        schema = [(c["index"], c["name"], c["total"]) for c in t["checkpoints"]]; break
            if schema is None:
                continue
            max_total = sum(s[2] for s in schema)
            rows = []
            for (obs, model) in ROW_ORDER:
                    t = cell.get((obs, model))
                    if t is None: continue
                    by_idx = {c["index"]: c for c in t["checkpoints"]}
                    # comet may differ in cp count -> align by name when possible
                    by_name = {c["name"]: c for c in t["checkpoints"]}
                    vals = []
                    for (ci, cname, ctot) in schema:
                        c = by_idx.get(ci)
                        if c is None or (c["name"] != cname and cname in by_name):
                            c = by_name.get(cname)
                        vals.append(None if c is None else
                                    {"result": c["result"], "total": c["total"],
                                     "mismatch": c["total"] != ctot})
                    rows.append({"obs": obs, "obs_label": OBS_LABEL[obs], "model": model,
                                 "model_label": MODEL_LABEL.get(model, model),
                                 "status": t["regrade_status"],
                                 "doc_state": t.get("doc_state", "unknown"),
                                 "total_result": t["total_result"],
                                 "total_points": t["total_points"],
                                 "cps": vals})
            insts[inst] = {"schema": [{"index": i, "name": n, "total": tt} for i, n, tt in schema],
                           "max_total": max_total, "rows": rows}
        if insts:
            report[task] = {"family": fam, "num": num, "split": split, "instances": insts}
    (OUT / "report_data.json").write_text(json.dumps(report, indent=2))
    print(f"tasks: {len(report)}  instances: {sum(len(v['instances']) for v in report.values())}")
    return report

def summary(report):
    """Overall points per (obs, model) across all re-graded trials."""
    agg = defaultdict(lambda: [0, 0, 0])   # result, total, n
    for task, tv in report.items():
        for inst, iv in tv["instances"].items():
            for r in iv["rows"]:
                if r["total_result"] is None: continue
                k = (r["obs"], r["model"])
                agg[k][0] += r["total_result"]; agg[k][1] += r["total_points"]; agg[k][2] += 1
    lines = []
    for k in sorted(agg, key=lambda k: (OBS_ORDER.index(k[0]), MODEL_ORDER.index(k[1]))):
        res, tot, n = agg[k]
        lines.append((OBS_LABEL[k[0]], MODEL_LABEL.get(k[1], k[1]), res, tot,
                      res / tot if tot else 0.0, n))
    return lines

if __name__ == "__main__":
    rep = build()
    print(f"\n{'Obs':12s} {'Model':11s} {'Points':>12s} {'Score':>8s} {'Trials':>7s}")
    for obs, model, res, tot, frac, n in summary(rep):
        print(f"{obs:12s} {model:11s} {res:6d}/{tot:5d} {frac:7.1%} {n:7d}")
