"""Aggregate per-checkpoint scores from the re-graded KNOWS trials."""
import csv, json, re, sys
from pathlib import Path
from collections import defaultdict, OrderedDict

REPO = Path("/Users/farhanishmam/GitHub Projects/BrowserGym-Knows")
SP = Path(__file__).resolve().parent
OUT = SP / "report"; OUT.mkdir(exist_ok=True)

MODEL_LABEL = {"gpt": "GPT-5.5", "claude": "Opus-4.7", "deepseek": "DeepSeek",
               "gemini": "Gemini-3.1", "comet": "Comet", "atlas": "Atlas"}
OBS_LABEL = {"final_axt": "AXT", "final_axt_ss": "AXT + SS", "comet": "AI Browser",
             "atlas": "AI Browser"}
OBS_ORDER = ["final_axt", "final_axt_ss", "comet"]
MODEL_ORDER = ["gpt", "deepseek", "claude", "gemini", "comet"]
ROW_ORDER = [("final_axt", "gpt"), ("final_axt", "deepseek"), ("final_axt", "claude"),
             ("final_axt_ss", "gpt"), ("final_axt_ss", "claude"),
             ("final_axt_ss", "deepseek"), ("comet", "comet")]
FAMILY_LABEL = {"docs": "Docs", "sheets": "Sheets", "slides": "Slides"}

# Retry/variant dirs: fold pure retries into their base split; keep the
# deliberate "not a Google table" condition as its own labelled variant.
SPLIT_FOLD = {"2_sheets_inst4_retry_20260429_0315": "2_sheets"}
SPLIT_DROP = {"55_sheets_rerun_movie_recommendation_4_20_2026-05-03_11-00-24_auto_login"}
SPLIT_VARIANT = {"38_sheets_not_google_table": ("Sheets-38 (no Google table)", "sheets", 38.5)}

def split_display(split):           # "1_docs" -> ("Docs-1", "docs", 1)
    if split in SPLIT_VARIANT: return SPLIT_VARIANT[split]
    split = SPLIT_FOLD.get(split, split)
    m = re.match(r"^(\d+)_(docs|sheets|slides)$", split)
    if m: return f"{FAMILY_LABEL[m.group(2)]}-{m.group(1)}", m.group(2), int(m.group(1))
    m = re.match(r"^(docs|sheets|slides)_(\d+)$", split)
    if m: return f"{FAMILY_LABEL[m.group(1)]}-{m.group(2)}", m.group(1), int(m.group(2))
    return split, "?", 0

def _doc_states():
    """Map exp_dir -> document state, measured from the live Workspace file.

    "empty" means the document holds no text, images, cells or slide content at
    all -- the agent produced nothing, which is a different failure from
    producing something that scored zero.
    """
    f = SP / "doc_content.json"
    if not f.is_file(): return {}
    out = {}
    for k, v in json.loads(f.read_text()).items():
        if not v.get("ok"): out[k] = "unknown"
        else: out[k] = "empty" if (v.get("units") or 0) == 0 else "ok"
    return out


def load_rows():
    doc_state = _doc_states()
    man = json.loads((SP / "manifest.json").read_text())
    prog = {}
    pf = SP / "progress.jsonl"
    if pf.exists():
        for line in pf.read_text().splitlines():
            if line.strip():
                r = json.loads(line); prog[r["exp_dir"]] = r
    rows, trials, problems = [], [], []
    for m in man:
        exp = m["exp_dir"]
        if m["split"] in SPLIT_DROP:
            continue
        st = prog.get(exp, {})
        ti_path = REPO / "results" / exp / "task_info.json"
        ti = json.loads(ti_path.read_text()) if ti_path.exists() else {}
        disp, fam, num = split_display(m["split"])
        base = dict(obs=m["obs"], obs_label=OBS_LABEL[m["obs"]], model=m["model"],
                    model_label=MODEL_LABEL.get(m["model"], m["model"]),
                    split=SPLIT_FOLD.get(m["split"], m["split"]), task=disp, family=fam, task_num=num,
                    instance=m["instance"], exp_dir=exp,
                    regrade_status=st.get("status", "not_run"),
                    doc_state=("missing" if st.get("status") != "ok"
                               else doc_state.get(exp, "unknown")))
        cps = ti.get("checkpoints") or []
        if st.get("status") != "ok" or not cps:
            problems.append({**base, "reason": st.get("error") or "no checkpoints in task_info"})
            trials.append({**base, "total_result": None, "total_points": None,
                           "score_fraction": None, "checkpoints": []})
            continue
        tot_r = ti.get("eval.score_result"); tot_t = ti.get("eval.score_total")
        trials.append({**base, "total_result": tot_r, "total_points": tot_t,
                       "score_fraction": ti.get("eval.score_fraction"),
                       "checkpoints": [{"index": c["index"], "name": c["name"],
                                        "result": c["result"], "total": c["total"]} for c in cps]})
        for c in cps:
            rows.append({**base, "total_result": tot_r, "total_points": tot_t,
                         "cp_index": c["index"], "cp_name": c["name"],
                         "cp_result": c["result"], "cp_total": c["total"],
                         "cp_fraction": c.get("fraction")})
    return rows, trials, problems

def load_comet():
    rows, trials = [], []
    for f in sorted((REPO / "comet_results").glob("*_results.json")):
        split_raw = f.name.replace("_results.json", "")      # docs_1
        disp, fam, num = split_display(split_raw)
        data = json.loads(f.read_text())
        for key, inst in data.items():
            instance = inst.get("instance") or int(key.split("_")[-1])
            base = dict(obs="comet", obs_label="AI Browser", model="comet",
                        model_label="Comet", split=split_raw, task=disp, family=fam,
                        task_num=num, instance=instance, exp_dir=str(f.relative_to(REPO)),
                        regrade_status="stale_old_evaluator")
            cps = inst.get("checkpoints") or []
            trials.append({**base, "total_result": inst.get("result"),
                           "total_points": inst.get("total"),
                           "score_fraction": (inst.get("result") / inst["total"]) if inst.get("total") else None,
                           "checkpoints": [{"index": i, "name": c["name"], "result": c["result"],
                                            "total": c["total"]} for i, c in enumerate(cps, 1)]})
            for i, c in enumerate(cps, 1):
                rows.append({**base, "total_result": inst.get("result"),
                             "total_points": inst.get("total"), "cp_index": i,
                             "cp_name": c["name"], "cp_result": c["result"],
                             "cp_total": c["total"],
                             "cp_fraction": (c["result"] / c["total"]) if c["total"] else None})
    return rows, trials

def load_atlas():
    """Atlas was graded from finished documents only -- no trajectories exist.

    Checkpoints flagged ``requires_browsing_history`` are scored purely from the
    agent's browsing history, which Atlas cannot supply, so they are 0 by
    construction rather than by failure. That flag is carried through so the
    report can mark them instead of printing a misleading zero.
    """
    f = REPO / "regrade_report" / "atlas_dictionary.json"
    if not f.is_file(): return [], []
    doc = json.loads(f.read_text())["atlas"]
    rows, trials = [], []
    for task, insts in doc["tasks"].items():
        for _, e in insts.items():
            base = dict(obs="atlas", obs_label="AI Browser", model="atlas",
                        model_label="Atlas", split=e["split"], task=e["task"],
                        family=e["family"], task_num=e["task_num"],
                        instance=e["instance"], exp_dir=e.get("doc_url") or "",
                        regrade_status="graded_from_document", doc_state="ok")
            cps = e.get("checkpoints") or []
            trials.append({**base, "total_result": e["score_result"],
                           "total_points": e["score_total"],
                           "score_fraction": e["score_fraction"],
                           "checkpoints": [{"index": c["index"], "name": c["name"],
                                            "result": c["result"], "total": c["max_points"],
                                            "no_history": bool(c.get("requires_browsing_history"))}
                                           for c in cps]})
            for c in cps:
                rows.append({**base, "total_result": e["score_result"],
                             "total_points": e["score_total"], "cp_index": c["index"],
                             "cp_name": c["name"], "cp_result": c["result"],
                             "cp_total": c["max_points"], "cp_fraction": c.get("fraction"),
                             "requires_browsing_history": bool(c.get("requires_browsing_history"))})
    return rows, trials


def main():
    rows, trials, problems = load_rows()
    crows, ctrials = load_comet()
    arows, atrials = load_atlas()
    allrows, alltrials = rows + crows + arows, trials + ctrials + atrials

    fields = ["obs", "obs_label", "model", "model_label", "split", "task", "family",
              "task_num", "instance", "cp_index", "cp_name", "cp_result", "cp_total",
              "cp_fraction", "total_result", "total_points", "regrade_status",
              "doc_state", "requires_browsing_history", "exp_dir"]
    with open(OUT / "scores_by_checkpoint.csv", "w", newline="") as fp:
        w = csv.DictWriter(fp, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        def _rank(r):
            k = (r["obs"], r["model"])
            return ROW_ORDER.index(k) if k in ROW_ORDER else 99
        for r in sorted(allrows, key=lambda r: (r["family"], r["task_num"], r["instance"],
                                                _rank(r), r["cp_index"])):
            w.writerow(r)
    (OUT / "scores_by_trial.json").write_text(json.dumps(alltrials, indent=2))
    (OUT / "problems.json").write_text(json.dumps(problems, indent=2))
    print(f"checkpoint rows: {len(allrows)}  (regraded {len(rows)} / comet {len(crows)} / atlas {len(arows)})")
    print(f"trials: {len(alltrials)}  problems: {len(problems)}")
    return alltrials, problems

if __name__ == "__main__":
    main()
