"""Emit one atlas-shaped dictionary per reported baseline.

`make_dictionary.py` produces a baseline-agnostic *schema* (what CP1..CPn mean
for each task/instance). This script instead emits one self-contained file per
baseline, matching the layout of `atlas_dictionary.json` / `.csv` so all
baselines -- including Atlas -- share a schema and the CSVs concatenate.

    <baseline>_dictionary.json   {"<baseline>": {label, obs, model, ..., tasks}}
    <baseline>_dictionary.csv    one row per checkpoint, atlas column order

The six baselines are (obs, model) pairs; every other pair present in
`scores_by_trial.json` -- Gemini in any mode, DeepSeek AXT+SS -- is dropped.
"""
import csv, json
from pathlib import Path
from collections import OrderedDict

SP = Path(__file__).resolve().parent
REPO = SP.parent
FAM_ORDER = {"docs": 0, "sheets": 1, "slides": 2}

# --- the six baselines, separated -------------------------------------------
BASELINES = OrderedDict([
    ("gpt_axt",      {"label": "GPT-AXT",      "obs": "final_axt",    "model": "gpt"}),
    ("deepseek_axt", {"label": "DeepSeek-AXT", "obs": "final_axt",    "model": "deepseek"}),
    ("opus_axt",     {"label": "Opus-AXT",     "obs": "final_axt",    "model": "claude"}),
    ("gpt_axt_ss",   {"label": "GPT-AXT+SS",   "obs": "final_axt_ss", "model": "gpt"}),
    ("opus_axt_ss",  {"label": "Opus-AXT+SS",  "obs": "final_axt_ss", "model": "claude"}),
    ("comet",        {"label": "Comet",        "obs": "comet",        "model": "comet"}),
])
PAIR_TO_BASELINE = {(v["obs"], v["model"]): k for k, v in BASELINES.items()}

CSV_FIELDS = ["baseline", "baseline_label", "obs", "model", "task", "family", "split",
              "instance", "cp", "checkpoint_name", "cp_result", "cp_max_points",
              "cp_fraction", "trial_result", "trial_total", "trial_fraction",
              "regrade_status", "doc_id"]


def _rank(entry):
    """Higher wins when two trials collide on (baseline, task, instance)."""
    return (entry["regrade_status"] == "ok", entry["score_fraction"] is not None)


def _resolve(name):
    """Prefer the regenerated file under report/, fall back to the checked-in copy."""
    for cand in (SP / "report" / name, SP / name):
        if cand.exists():
            return cand
    raise FileNotFoundError(f"{name} not found in {SP}/report or {SP}")


def _doc_ref(exp_dir):
    """(doc_id, doc_url) for a trial, read from its task_info.json."""
    p = REPO / "results" / exp_dir / "task_info.json"
    if not p.exists():
        return None, None
    try:
        ti = json.loads(p.read_text())
    except (OSError, json.JSONDecodeError):
        return None, None
    return (ti.get("created_doc_id") or ti.get("doc_id")), ti.get("created_doc_url")


def build():
    trials = json.loads(_resolve("scores_by_trial.json").read_text())

    out = OrderedDict((k, OrderedDict()) for k in BASELINES)
    dropped, collisions = {}, []
    for t in trials:
        bk = PAIR_TO_BASELINE.get((t["obs"], t["model"]))
        if bk is None:
            key = f'{t["obs"]}/{t["model"]}'
            dropped[key] = dropped.get(key, 0) + 1
            continue
        doc_id, doc_url = _doc_ref(t["exp_dir"]) if bk != "comet" else (None, None)
        entry = {
            "task": t["task"], "family": t["family"], "task_num": t["task_num"],
            "split": t["split"], "instance": t["instance"], "exp_dir": t["exp_dir"],
            "doc_id": doc_id, "doc_url": doc_url,
            "regrade_status": t["regrade_status"],
            "score_result": t["total_result"], "score_total": t["total_points"],
            "score_fraction": t["score_fraction"],
            "checkpoints": [
                {"cp": f'CP{c["index"]}', "index": c["index"], "name": c["name"],
                 "result": c["result"], "max_points": c["total"],
                 "fraction": (c["result"] / c["total"]) if c["total"] else None}
                for c in (t.get("checkpoints") or [])
            ],
        }
        slot = out[bk].setdefault(t["task"], OrderedDict())
        ikey = f'instance_{t["instance"]}'
        prev = slot.get(ikey)
        if prev is None:
            slot[ikey] = entry
        else:
            # A retry dir folded onto its base split (SPLIT_FOLD) collides with the
            # original attempt. Keep the graded one; record the loser rather than
            # letting iteration order decide silently.
            win, lose = ((entry, prev) if _rank(entry) > _rank(prev) else (prev, entry))
            win.setdefault("superseded", []).append(
                {k: lose[k] for k in ("exp_dir", "regrade_status", "score_result",
                                      "score_total", "score_fraction")})
            slot[ikey] = win
            collisions.append((BASELINES[bk]["label"], t["task"], t["instance"],
                               win["exp_dir"], lose["exp_dir"]))

    doc = OrderedDict()
    for bk, meta in BASELINES.items():
        tasks = out[bk]

        def task_sort_key(tname):
            first = next(iter(tasks[tname].values()))
            return (FAM_ORDER.get(first["family"], 9), first["task_num"], tname)

        ordered_tasks = OrderedDict()
        for task in sorted(tasks, key=task_sort_key):
            ordered_tasks[task] = OrderedDict(
                sorted(tasks[task].items(), key=lambda kv: kv[1]["instance"]))
        scored = [e for v in ordered_tasks.values() for e in v.values()
                  if e["score_fraction"] is not None]
        doc[bk] = {
            "label": meta["label"], "obs": meta["obs"], "model": meta["model"],
            "n_trials": sum(len(v) for v in ordered_tasks.values()),
            "n_scored": len(scored),
            "mean_score_fraction": (sum(e["score_fraction"] for e in scored) / len(scored))
                                   if scored else None,
            "tasks": ordered_tasks,
        }
    return doc, dropped, collisions


def write_baseline(bk, b):
    """One atlas-shaped json/csv pair for a single baseline."""
    (SP / f"{bk}_dictionary.json").write_text(json.dumps({bk: b}, indent=2))
    with open(SP / f"{bk}_dictionary.csv", "w", newline="") as fp:
        w = csv.writer(fp)
        w.writerow(CSV_FIELDS)
        for task, insts in b["tasks"].items():
            for _, e in insts.items():
                head = [bk, b["label"], b["obs"], b["model"], task, e["family"],
                        e["split"], e["instance"]]
                tail = [e["score_result"], e["score_total"], e["score_fraction"],
                        e["regrade_status"], e["doc_id"]]
                if not e["checkpoints"]:
                    w.writerow(head + ["", "", "", "", ""] + tail)
                for c in e["checkpoints"]:
                    w.writerow(head + [c["cp"], c["name"], c["result"],
                                       c["max_points"], c["fraction"]] + tail)


def main():
    doc, dropped, collisions = build()
    for bk, b in doc.items():
        write_baseline(bk, b)

    print(f"{'file':<30}{'label':<15}{'obs':<14}{'trials':>7}{'scored':>8}{'mean':>8}{'doc_id':>8}")
    for bk, b in doc.items():
        mean = f'{b["mean_score_fraction"]:.3f}' if b["mean_score_fraction"] is not None else "-"
        n_doc = sum(1 for v in b["tasks"].values() for e in v.values() if e["doc_id"])
        print(f'{bk + "_dictionary":<30}{b["label"]:<15}{b["obs"]:<14}'
              f'{b["n_trials"]:>7}{b["n_scored"]:>8}{mean:>8}{n_doc:>8}')
    if collisions:
        print("\ncollisions resolved (kept the graded trial):")
        for lbl, task, inst, kept, lost in collisions:
            print(f"  {lbl} {task} inst{inst}\n      kept {kept}\n      lost {lost}")
    if dropped:
        print("\ndropped (not among the six baselines):")
        for k, v in sorted(dropped.items()):
            print(f"  {k:<26}{v:>4} trials")
    print(f"\nwrote {len(doc)} dictionaries: <baseline>_dictionary.json / .csv")


if __name__ == "__main__":
    main()
