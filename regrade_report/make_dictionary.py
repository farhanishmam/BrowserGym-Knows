"""Emit the checkpoint dictionary: what CP1..CPn mean for every task/instance.

Produces the authoritative mapping from the compact CP labels used in the
scorecard to the real checkpoint names, their point weights and the evaluator
steps underneath them.
"""
import csv, json, re
from pathlib import Path
from collections import OrderedDict, defaultdict

SP = Path(__file__).resolve().parent
OUT = SP / "report"
REPO = Path("/Users/farhanishmam/GitHub Projects/BrowserGym-Knows")
FAM_ORDER = {"docs": 0, "sheets": 1, "slides": 2}

def main():
    man = json.loads((SP / "manifest.json").read_text())
    trials = json.loads((OUT / "scores_by_trial.json").read_text())
    # exp_dir -> (task, instance, family, split)
    meta = {}
    for t in trials:
        if t["obs"] == "comet": continue
        meta[t["exp_dir"]] = t

    # one graded trial per (task, instance) supplies the schema
    schema = OrderedDict()
    for m in man:
        t = meta.get(m["exp_dir"])
        if t is None: continue
        p = REPO / "results" / m["exp_dir"] / "task_info.json"
        if not p.exists(): continue
        ti = json.loads(p.read_text())
        cps = ti.get("checkpoints") or []
        if not cps: continue
        key = (t["family"], t["task_num"], t["task"], t["instance"])
        if key in schema: continue
        schema[key] = {
            "task": t["task"], "family": t["family"], "split": t["split"],
            "instance": t["instance"], "gym_task_family": ti.get("task_family"),
            "workspace_kind": ti.get("workspace_kind"),
            "max_total": sum(c["total"] for c in cps),
            "checkpoints": [
                {"cp": f"CP{c['index']}", "index": c["index"], "name": c["name"],
                 "max_points": c["total"],
                 "steps": [{"step_id": s.get("step_id"), "name": s.get("name"),
                            "max_score": s.get("max_score"),
                            "category": s.get("category")}
                           for s in (c.get("steps") or [])]}
                for c in cps],
        }

    ordered = OrderedDict()
    for key in sorted(schema, key=lambda k: (FAM_ORDER.get(k[0], 9), k[1], k[3])):
        e = schema[key]
        ordered.setdefault(e["task"], OrderedDict())[f"instance_{e['instance']}"] = e
    (OUT / "checkpoint_dictionary.json").write_text(json.dumps(ordered, indent=2))

    # flat CSV companion
    with open(OUT / "checkpoint_dictionary.csv", "w", newline="") as fp:
        w = csv.writer(fp)
        w.writerow(["task", "family", "split", "instance", "cp", "checkpoint_name",
                    "cp_max_points", "instance_max_points", "step_id", "step_name",
                    "step_max_score", "step_category"])
        for task, insts in ordered.items():
            for _, e in insts.items():
                for c in e["checkpoints"]:
                    if not c["steps"]:
                        w.writerow([task, e["family"], e["split"], e["instance"], c["cp"],
                                    c["name"], c["max_points"], e["max_total"], "", "", "", ""])
                    for s in c["steps"]:
                        w.writerow([task, e["family"], e["split"], e["instance"], c["cp"],
                                    c["name"], c["max_points"], e["max_total"],
                                    s["step_id"], s["name"], s["max_score"], s["category"]])

    n_cp = sum(len(e["checkpoints"]) for i in ordered.values() for e in i.values())
    n_st = sum(len(c["steps"]) for i in ordered.values() for e in i.values()
               for c in e["checkpoints"])
    print(f"tasks={len(ordered)} instances={sum(len(v) for v in ordered.values())} "
          f"checkpoints={n_cp} steps={n_st}")
    print("wrote checkpoint_dictionary.json / .csv")

if __name__ == "__main__":
    main()
