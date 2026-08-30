"""Per-model run-selection dictionary.

Under the best-of policy a cell may be served by any of its candidate runs, so
record which run was chosen for every (mode, model, task, instance), what else
was considered, and what each candidate scored.
"""
import csv, json
from pathlib import Path
from collections import OrderedDict

SP = Path(__file__).resolve().parent
OUT = SP / "report"
REPO = Path("/Users/farhanishmam/GitHub Projects/BrowserGym-Knows")
MODEL_LABEL = {"gpt": "GPT-5.5", "deepseek": "DeepSeek", "claude": "Opus-4.7"}
OBS_LABEL = {"final_axt": "AXT", "final_axt_ss": "AXT + SS"}
ROW_ORDER = [("final_axt","gpt"),("final_axt","deepseek"),("final_axt","claude"),
             ("final_axt_ss","gpt"),("final_axt_ss","claude")]
FAM = {"docs": 0, "sheets": 1, "slides": 2}

def score(exp):
    p = REPO / "results" / exp / "task_info.json"
    if not p.exists(): return None
    ti = json.loads(p.read_text())
    r, t = ti.get("eval.score_result"), ti.get("eval.score_total")
    return None if (r is None or not t) else {"result": r, "total": t, "fraction": r / t}

def main():
    man = json.loads((SP / "manifest.json").read_text())
    prog = {}
    for l in (SP / "progress.jsonl").read_text().splitlines():
        if l.strip():
            r = json.loads(l); prog[r["exp_dir"]] = r
    trials = {t["exp_dir"]: t for t in json.loads((OUT / "scores_by_trial.json").read_text())}

    out = OrderedDict()
    flat = []
    for m in sorted(man, key=lambda m: (ROW_ORDER.index((m["obs"], m["model"]))
                                        if (m["obs"], m["model"]) in ROW_ORDER else 9,
                                        m["split"], m["instance"])):
        key = (m["obs"], m["model"])
        if key not in ROW_ORDER: continue
        label = f'{OBS_LABEL[m["obs"]]} | {MODEL_LABEL[m["model"]]}'
        t = trials.get(m["exp_dir"], {})
        cands = []
        for c in m["considered"]:
            s = score(c)
            cands.append({"exp_dir": c, "graded": prog.get(c, {}).get("status") == "ok",
                          "score": s, "chosen": c == m["exp_dir"]})
        rec = {"task": t.get("task"), "split": m["split"], "instance": m["instance"],
               "mode": OBS_LABEL[m["obs"]], "model": MODEL_LABEL[m["model"]],
               "policy": m["selection"], "n_candidates": m["n_candidates"],
               "chosen_run": m["exp_dir"], "chosen_score": score(m["exp_dir"]),
               "doc_state": t.get("doc_state"), "candidates": cands}
        # key on the split too: a folded retry can share task+instance and would
        # otherwise overwrite the record silently
        k = f'{t.get("task")} · instance {m["instance"]} [{m["split"]}]'
        out.setdefault(label, OrderedDict())[k] = rec
        cs = rec["chosen_score"] or {}
        flat.append([label, rec["task"], m["split"], m["instance"], m["selection"],
                     m["n_candidates"], cs.get("result"), cs.get("total"),
                     f'{cs.get("fraction"):.4f}' if cs.get("fraction") is not None else "",
                     rec["doc_state"], m["exp_dir"],
                     " | ".join(c["exp_dir"] for c in cands if not c["chosen"])])

    (OUT / "run_selection_by_model.json").write_text(json.dumps(out, indent=2))
    with open(OUT / "run_selection_by_model.csv", "w", newline="") as fp:
        w = csv.writer(fp)
        w.writerow(["mode_model","task","split","instance","policy","n_candidates",
                    "chosen_result","chosen_total","chosen_fraction","doc_state",
                    "chosen_run","other_candidates"])
        w.writerows(flat)
    multi = sum(1 for r in flat if r[5] > 1)
    print(f"selection records: {len(flat)}  (cells with >1 candidate: {multi})")
    for k, v in out.items(): print(f"  {k:22s} {len(v)} cells")

if __name__ == "__main__":
    main()
