"""Re-grade Comet's Google Workspace documents with the current evaluators.

``comet_results/`` holds Comet's scores from the *previous* evaluators and carries
no document ids, but the documents themselves are still on the benchmark Drive
(owned by the browser account), titled ``Comet_<Family>_<split>_Instance_<n>``
(with variants: ``Comet Docs 5 Instance 5``, ``Comet_Doc1_Instance1``,
``..._Attempt_2`` / ``..._Run_2`` re-runs, ``(Updated)`` / ``[Updated]`` prefixes).
This script finds them, grades each one exactly like ``grade_atlas.py`` grades
Atlas (documents only, ``browsing_history=[]``), and emits
``comet_regraded_dictionary.json`` / ``.csv`` in the ``atlas_dictionary`` shape
under the key ``comet``.

Document discovery (``--discover``, cached in ``comet_docs.json``):
  * Drive API search ``name contains 'Comet'`` **as the evaluator service account**
    -- so only documents already shared with it are found;
  * ``workspace_doc_id`` fields inside ``comet_results/*.json`` (slides_17 has them);
  * ``comet_docs.md`` beside this file, if present: the ``atlas_docs.md`` format
    (``Docs 1`` header, one link per instance, ``-`` for "not provided").
When several documents exist for one (split, instance) -- a re-run or an
"(Updated)" copy -- the most recently created one is canonical and the others are
graded too and kept under ``alternates``.

Every grade runs in a subprocess with ``cwd = browsergym/knows`` through
``grade_atlas.py --grade-one`` (see README.md, "The working-directory trap");
the Sheets-API-quota and 403/404 checks from ``grade_atlas._run_child`` apply.

Usage:
    python regrade_report/grade_comet.py --discover          # refresh comet_docs.json
    python regrade_report/grade_comet.py [--jobs 3] [--force] [--only sheets_2]
    python regrade_report/grade_comet.py --assemble-only
"""
import argparse, csv, json, os, re, subprocess, sys, time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

SP = Path(__file__).resolve().parent
sys.path.insert(0, str(SP))
import grade_atlas as GA  # noqa: E402  (shared machinery: grade_one child, _cp_entry, flags)

REPO = GA.REPO
EVAL_CWD = GA.EVAL_CWD
PYBIN = GA.PYBIN
GRADES = SP / "comet_grades"
LOGS = SP / "comet_logs"
DOCS_FILE = SP / "comet_docs.json"
DOCS_MD = SP / "comet_docs.md"
OLD_RESULTS = REPO / "comet_results"
SA_FILE = REPO / "browsergym" / "knows" / "auth-data" / "service-account.json"
OWNER = "agentbenchmark@gmail.com"      # the benchmark browser account that ran Comet
FAM_ORDER = GA.FAM_ORDER
URL_SEGMENT = GA.URL_SEGMENT
MIME_FAMILY = {"application/vnd.google-apps.document": "docs",
               "application/vnd.google-apps.spreadsheet": "sheets",
               "application/vnd.google-apps.presentation": "slides"}
TITLE_RE = re.compile(r"comet[\W_]*(doc|sheet|slide)s?[\W_]*(\d+)[\W_]*instance[\W_]*(\d+)", re.I)  # \W excludes "_"
SPLITS = sorted(p.name.replace("_results.json", "") for p in OLD_RESULTS.glob("*_results.json"))

# (split, instance) -> doc id that is canonical DESPITE not being the newest copy.
# sheets_2 exists twice on Drive (created 04-29 and 05-08). The reported comet_results
# scores match the 04-29 documents EXACTLY on all five instances when re-graded
# (113/127, 91/99, 106/114, 131/169, 90/113 -- the evaluator barely changed for this
# split), while the 05-08 copies score far lower (83, 20, 57, 44, 80) -- so the run
# behind comet_results is the 04-29 set and the 05-08 set is a later, worse re-run.
# (docs_1 keeps the newest copy: the old-eval position details -- name 17% from top,
# signature 70% -- match the 05-04 Run_2/Attempt_2 documents, not the 04-28 ones.)
CANONICAL_OVERRIDE = {
    ("sheets_2", 1): "1ZErHR8f3Tu91_iFDcME88JMIv3YnOwSvgKbhiKeYdyA",
    ("sheets_2", 2): "1qkRHqv0FjQVlthZupMzRMTVJ0fyiPt0G4HgMgnzIDco",
    ("sheets_2", 3): "14auYQTNz98eZryO3GdLNuW9KJ40KMhLyvFx8lWAeHwQ",
    ("sheets_2", 4): "1N8BORoPOFtklBP3tGV6cgSOOoav13A7pT6mL6xmCIwQ",
    ("sheets_2", 5): "1rsVs9GlTnljp6mD0rD59XFF66ZoDrEl0YLgcOlHC9pY",
}

NOTES = [
    "Graded from the finished documents only (Comet's trajectories / browsing history are not "
    "in this repo); browsing_history was passed as []. The old-evaluator scores from "
    "comet_results/ are kept per instance under previous_eval for comparison.",
    "Checkpoints flagged requires_browsing_history=true are graded solely from browsing_history "
    "and score 0 here by construction; partially history-bound checkpoints list their "
    "unreachable steps in browsing_history_steps / browsing_history_points (same tables as "
    "grade_atlas.py). The previous_eval scores DID have Comet's browsing history for some "
    "splits (docs_5, docs_31, sheets_45, sheets_55, slides_20, slides_29, slides_30, "
    "slides_39), so those checkpoints are not comparable old-vs-new.",
    "Documents were discovered as the evaluator service account, so only documents already "
    "shared with it were found; instances with regrade_status=no_document were not.",
    "Where several documents exist for an instance (re-runs, '(Updated)' copies) the most "
    "recently created one is canonical (CANONICAL_OVERRIDE lists the exceptions: sheets_2 "
    "uses the 04-29 set, which reproduces the reported old-eval scores exactly; the 05-08 "
    "copies are a later, worse re-run kept under alternates); the others are graded under "
    "alternates.",
    "Slides-30 is graded with the client-list Google Doc from task.md passed as client_doc_id.",
]


def _split_meta(split):
    family, num = split.split("_")
    return family, int(num)


def _task_name(split):
    family, num = _split_meta(split)
    return f"{family.capitalize()}-{num}"


# --------------------------------------------------------------------------- #
# discovery                                                                    #
# --------------------------------------------------------------------------- #
def _drive_sa():
    from google.oauth2 import service_account
    from googleapiclient.discovery import build
    creds = service_account.Credentials.from_service_account_file(
        str(SA_FILE), scopes=["https://www.googleapis.com/auth/drive"])
    return build("drive", "v3", credentials=creds, cache_discovery=False)


def _parse_title(title, family_hint=None):
    m = TITLE_RE.search(title)
    if not m:
        return None
    fam = {"doc": "docs", "sheet": "sheets", "slide": "slides"}[m.group(1).lower()]
    if family_hint and fam != family_hint:
        return None
    return f"{fam}_{int(m.group(2))}", int(m.group(3))


def _from_drive_search(drive):
    out, tok = [], None
    while True:
        res = drive.files().list(
            q="name contains 'Comet' and trashed=false",
            fields="nextPageToken,files(id,name,mimeType,createdTime,modifiedTime,owners(emailAddress))",
            pageSize=500, pageToken=tok).execute()
        for f in res.get("files", []):
            owners = [o.get("emailAddress") for o in f.get("owners", [])]
            fam = MIME_FAMILY.get(f["mimeType"])
            if OWNER not in owners or not fam:
                continue
            parsed = _parse_title(f["name"], fam)
            if not parsed:
                continue
            split, inst = parsed
            out.append({"split": split, "instance": inst, "id": f["id"], "title": f["name"],
                        "created": f["createdTime"], "modified": f["modifiedTime"],
                        "source": "drive_search_sa"})
        tok = res.get("nextPageToken")
        if not tok:
            break
    return out


def _from_old_results(drive):
    out = []
    for split in SPLITS:
        data = json.loads((OLD_RESULTS / f"{split}_results.json").read_text())
        for key, inst in data.items():
            doc_id = inst.get("workspace_doc_id")
            if not doc_id:
                continue
            n = inst.get("instance") or int(key.split("_")[-1])
            rec = {"split": split, "instance": n, "id": doc_id, "title": None,
                   "created": None, "modified": None, "source": "comet_results.workspace_doc_id"}
            try:
                f = drive.files().get(fileId=doc_id, fields="name,createdTime,modifiedTime").execute()
                rec.update(title=f["name"], created=f["createdTime"], modified=f["modifiedTime"])
            except Exception as e:  # noqa: BLE001
                rec["lookup_error"] = str(e)[:200]
            out.append(rec)
    return out


def _from_docs_md(drive):
    """comet_docs.md in the atlas_docs.md format: '<Family> <n>' header, links, '-' = missing."""
    if not DOCS_MD.is_file():
        return []
    out, split, inst = [], None, 0
    for line in DOCS_MD.read_text().splitlines():
        s = line.strip()
        if not s:
            continue
        h = re.match(r"(Docs|Sheets|Slides)\s+(\d+)\s*$", s, re.I)
        if h:
            split, inst = f"{h.group(1).lower()}_{int(h.group(2))}", 0
            continue
        if split is None:
            continue
        inst += 1
        if s == "-":
            continue
        m = re.search(r"/d/([A-Za-z0-9_-]+)", s)
        if not m:
            continue
        rec = {"split": split, "instance": inst, "id": m.group(1), "title": None,
               "created": None, "modified": None, "source": "comet_docs.md"}
        try:
            f = drive.files().get(fileId=rec["id"], fields="name,createdTime,modifiedTime").execute()
            rec.update(title=f["name"], created=f["createdTime"], modified=f["modifiedTime"])
            # The document's own title outranks the paste position: a link pasted on the
            # wrong line (seen: Comet_Slides_26_Instance_3 pasted as instance 1) would
            # otherwise be graded with the wrong instance's evaluator.
            parsed = _parse_title(f["name"])
            if parsed and parsed != (split, inst):
                print(f"  note: {f['name']!r} pasted as {split}#{inst}, title says "
                      f"{parsed[0]}#{parsed[1]} -- trusting the title")
                rec["split"], rec["instance"] = parsed
                rec["pasted_as"] = f"{split}#{inst}"
        except Exception as e:  # noqa: BLE001
            rec["lookup_error"] = str(e)[:200]
        out.append(rec)
    return out


def discover():
    drive = _drive_sa()
    cands = _from_drive_search(drive) + _from_old_results(drive) + _from_docs_md(drive)
    seen, uniq = set(), []
    for c in cands:
        if c["id"] in seen:
            continue
        seen.add(c["id"]); uniq.append(c)
    by = OrderedDict()
    for c in sorted(uniq, key=lambda c: (c["split"], c["instance"], c.get("created") or "")):
        by.setdefault(c["split"], OrderedDict()).setdefault(str(c["instance"]), []).append(c)
    doc = OrderedDict([("discovered_at", time.strftime("%Y-%m-%d %H:%M")),
                       ("discovered_as", "evaluator service account (only documents shared with it)"),
                       ("candidates", by)])
    DOCS_FILE.write_text(json.dumps(doc, indent=2))
    n_docs = sum(len(v) for insts in by.values() for v in insts.values())
    n_inst = sum(len(insts) for insts in by.values())
    print(f"discovered {n_docs} documents covering {n_inst} (split, instance) pairs -> {DOCS_FILE.name}")
    return doc


def load_docs():
    """{split: {instance: {"canonical": rec, "alternates": [rec, ...]}}} from comet_docs.json."""
    if not DOCS_FILE.is_file():
        sys.exit("comet_docs.json missing -- run with --discover first")
    cands = json.loads(DOCS_FILE.read_text())["candidates"]
    out = OrderedDict()
    for split in SPLITS:
        insts = cands.get(split, {})
        for ikey, recs in insts.items():
            recs = [r for r in recs if not r.get("lookup_error")]
            if not recs:
                continue
            recs = sorted(recs, key=lambda r: r.get("created") or "", reverse=True)
            override = CANONICAL_OVERRIDE.get((split, int(ikey)))
            if override and any(r["id"] == override for r in recs):
                recs = ([r for r in recs if r["id"] == override]
                        + [r for r in recs if r["id"] != override])
            out.setdefault(split, OrderedDict())[int(ikey)] = {
                "canonical": recs[0], "alternates": recs[1:]}
    return out


# --------------------------------------------------------------------------- #
# grading                                                                      #
# --------------------------------------------------------------------------- #
def _stem(split, instance, doc_id):
    return f"{split}_instance_{instance}_{doc_id}"


def _run_child(split, instance, doc_id, timeout):
    stem = _stem(split, instance, doc_id)
    out = GRADES / f"{stem}.json"
    cmd = [PYBIN, str(SP / "grade_atlas.py"), "--grade-one", split, str(instance), doc_id, str(out)]
    env = dict(os.environ, PYTHONWARNINGS="ignore")
    t0 = time.time()
    try:
        p = subprocess.run(cmd, cwd=EVAL_CWD, env=env, capture_output=True, text=True, timeout=timeout)
        rc, so, se = p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired as e:
        rc, so, se = 124, (e.stdout or ""), "TIMEOUT"
    text = (so or "") + "\n--- STDERR ---\n" + (se or "")
    (LOGS / f"{stem}.log").write_text(text)
    api_err = None
    if GA.API_ERROR_RE.search(text):
        api_err = "Google API HttpError 429 (rate limit) while grading -- evaluator returned a silent 0; re-run"
    elif re.search(r"HttpError 40[34][^\n]*" + re.escape(doc_id), text):
        api_err = "Google API HttpError 403/404 fetching the workspace doc (not shared with the service account?)"
    if rc != 0 or not out.exists() or api_err:
        err = api_err or ((se or "").strip().splitlines()[-1][:300] if (se or "").strip() else f"rc={rc}")
        out.write_text(json.dumps({
            "split": split, "instance": instance, "doc_id": doc_id, "status": "fail",
            "seconds": round(time.time() - t0, 1), "error": err,
            "score_result": None, "score_total": None, "score_fraction": None, "checkpoints": [],
        }, indent=2))
    return json.loads(out.read_text())


def _old_eval(split, instance):
    p = OLD_RESULTS / f"{split}_results.json"
    if not p.is_file():
        return None
    inst = json.loads(p.read_text()).get(f"instance_{instance}")
    if not inst:
        return None
    return OrderedDict([
        ("score_result", inst.get("result")), ("score_total", inst.get("total")),
        ("score_fraction", (inst["result"] / inst["total"]) if inst.get("total") else None),
        ("checkpoints", [OrderedDict([("cp", f"CP{i}"), ("index", i), ("name", c["name"]),
                                      ("result", c["result"]), ("max_points", c["total"])])
                         for i, c in enumerate(inst.get("checkpoints") or [], 1)]),
    ])


def _grade_entry(split, instance, rec):
    p = GRADES / f"{_stem(split, instance, rec['id'])}.json"
    if not p.exists():
        return None
    g = json.loads(p.read_text())
    e = OrderedDict([
        ("doc_id", rec["id"]), ("doc_url", GA._doc_url(split, rec["id"])),
        ("doc_title", rec.get("title")), ("doc_created", rec.get("created")),
        ("doc_source", rec.get("source")),
        ("regrade_status", g["status"]),
        ("score_result", g.get("score_result")), ("score_total", g.get("score_total")),
        ("score_fraction", g.get("score_fraction")),
        ("checkpoints", [GA._cp_entry(split, instance, c) for c in g.get("checkpoints") or []]),
    ])
    e["browsing_history_points"] = sum(c["browsing_history_points"] for c in e["checkpoints"])
    if g["status"] != "ok":
        e["error"] = g.get("error")
    return e


def _assemble(docs):
    tasks = OrderedDict()
    for split in SPLITS:
        family, num = _split_meta(split)
        task_name = _task_name(split)
        for inst in range(1, 6):
            d = docs.get(split, {}).get(inst)
            entry = OrderedDict([
                ("task", task_name), ("family", family), ("task_num", num),
                ("split", f"{num}_{family}"), ("instance", inst), ("exp_dir", None),
            ])
            if d is None:
                entry.update([("doc_id", None), ("doc_url", None), ("regrade_status", "no_document"),
                              ("source", "old_evaluator_only"), ("score_result", None),
                              ("score_total", None), ("score_fraction", None), ("checkpoints", []),
                              ("browsing_history_points", 0)])
            else:
                g = _grade_entry(split, inst, d["canonical"])
                if g is None:
                    entry.update([("doc_id", d["canonical"]["id"]),
                                  ("doc_url", GA._doc_url(split, d["canonical"]["id"])),
                                  ("doc_title", d["canonical"].get("title")),
                                  ("regrade_status", "not_graded"), ("source", "regraded"),
                                  ("score_result", None), ("score_total", None),
                                  ("score_fraction", None), ("checkpoints", []),
                                  ("browsing_history_points", 0)])
                else:
                    entry.update(g)
                    entry["source"] = "regraded"
                alts = []
                for a in d["alternates"]:
                    ga = _grade_entry(split, inst, a)
                    alts.append(ga or OrderedDict([("doc_id", a["id"]), ("doc_title", a.get("title")),
                                                   ("regrade_status", "not_graded")]))
                if alts:
                    entry["alternates"] = alts
            entry["previous_eval"] = _old_eval(split, inst)
            tasks.setdefault(task_name, OrderedDict())[f"instance_{inst}"] = entry

    ordered = OrderedDict()
    for task in sorted(tasks, key=lambda t: (FAM_ORDER[next(iter(tasks[t].values()))["family"]],
                                             next(iter(tasks[t].values()))["task_num"])):
        ordered[task] = tasks[task]
    scored = [e for v in ordered.values() for e in v.values() if e["score_fraction"] is not None]
    prev = [e["previous_eval"]["score_fraction"] for e in scored
            if e.get("previous_eval") and e["previous_eval"]["score_fraction"] is not None]
    doc = OrderedDict([("comet", OrderedDict([
        ("label", "Comet"), ("obs", "comet"), ("model", "comet"),
        ("evaluator_commit", _evaluator_commit()),
        ("n_trials", sum(len(v) for v in ordered.values())),
        ("n_scored", len(scored)),
        ("mean_score_fraction", sum(e["score_fraction"] for e in scored) / len(scored) if scored else None),
        ("mean_previous_eval_fraction_same_instances", sum(prev) / len(prev) if prev else None),
        ("notes", NOTES),
        ("tasks", ordered),
    ]))])
    (SP / "comet_regraded_dictionary.json").write_text(json.dumps(doc, indent=2))

    with open(SP / "comet_regraded_dictionary.csv", "w", newline="") as fp:
        w = csv.writer(fp)
        w.writerow(["baseline", "baseline_label", "obs", "model", "task", "family", "split",
                    "instance", "cp", "checkpoint_name", "cp_result", "cp_max_points",
                    "cp_fraction", "trial_result", "trial_total", "trial_fraction",
                    "regrade_status", "source", "exp_dir",
                    "cp_requires_browsing_history", "cp_browsing_history_points", "doc_id",
                    "prev_eval_trial_result", "prev_eval_trial_total"])
        b = doc["comet"]
        for task, insts in b["tasks"].items():
            for _, e in insts.items():
                base = ["comet", b["label"], b["obs"], b["model"], task, e.get("family"),
                        e.get("split"), e["instance"]]
                pe = e.get("previous_eval") or {}
                tail = [e["score_result"], e["score_total"], e["score_fraction"],
                        e.get("regrade_status"), e.get("source"), e.get("exp_dir")]
                ptail = [pe.get("score_result"), pe.get("score_total")]
                if not e.get("checkpoints"):
                    w.writerow(base + ["", "", "", "", ""] + tail + ["", "", e.get("doc_id")] + ptail)
                for c in e["checkpoints"]:
                    w.writerow(base + [c["cp"], c["name"], c["result"], c["max_points"], c.get("fraction")]
                               + tail + [c.get("requires_browsing_history", False),
                                         c.get("browsing_history_points", 0), e.get("doc_id")] + ptail)
    return doc


def _evaluator_commit():
    try:
        return subprocess.run(["git", "-C", str(EVAL_CWD), "log", "-1", "--format=%h %s"],
                              capture_output=True, text=True, timeout=10).stdout.strip()
    except Exception:  # noqa: BLE001
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--discover", action="store_true", help="(re)build comet_docs.json and exit")
    ap.add_argument("--jobs", type=int, default=3, help="keep <=3: Sheets API quota (see README)")
    ap.add_argument("--timeout", type=int, default=1200)
    ap.add_argument("--force", action="store_true", help="re-grade even if a grade file exists")
    ap.add_argument("--only", default="",
                    help="comma-separated substring filters on '<split>_instance_<n>'")
    ap.add_argument("--no-alternates", action="store_true", help="grade canonical documents only")
    ap.add_argument("--assemble-only", action="store_true")
    a = ap.parse_args()

    if a.discover:
        discover()
        return 0

    docs = load_docs()
    GRADES.mkdir(exist_ok=True); LOGS.mkdir(exist_ok=True)
    if not a.assemble_only:
        # One work item per (split, instance); its documents (canonical, then alternates) are
        # graded SEQUENTIALLY. Several evaluators write scratch files into the instance's own
        # task folder (docs_1: data/cropped_images/), so two documents of the same instance
        # graded in parallel clobber each other -- seen as a FileNotFoundError on a cropped
        # image, and, worse, as one document's images being scored against the other's.
        filters = [f for f in a.only.split(",") if f]
        groups = []
        for split, insts in docs.items():
            for inst, d in insts.items():
                stem = f"{split}_instance_{inst}"
                if filters and not any(f in stem for f in filters):
                    continue
                recs = [d["canonical"]] + ([] if a.no_alternates else d["alternates"])
                ids = []
                for rec in recs:
                    p = GRADES / f"{_stem(split, inst, rec['id'])}.json"
                    if p.exists() and not a.force:
                        try:
                            if json.loads(p.read_text()).get("status") == "ok":
                                continue
                        except Exception:  # noqa: BLE001
                            pass
                    ids.append(rec["id"])
                if ids:
                    groups.append((split, inst, ids))
        n_docs = sum(1 + len(d["alternates"]) for insts in docs.values() for d in insts.values())
        n_todo = sum(len(g[2]) for g in groups)
        print(f"docs={n_docs} todo={n_todo} groups={len(groups)} jobs={a.jobs}", flush=True)
        t0 = time.time()

        def _run_group(split, inst, ids):
            return [(d, _run_child(split, inst, d, a.timeout)) for d in ids]

        n = 0
        with ThreadPoolExecutor(max_workers=a.jobs) as ex:
            futs = {ex.submit(_run_group, s, i, ids): (s, i) for s, i, ids in groups}
            for f in as_completed(futs):
                s, i = futs[f]
                for d, r in f.result():
                    n += 1
                    if r["status"] == "ok":
                        print(f"[{n}/{n_todo}] ok   {r['seconds']:6.1f}s  {s} inst{i} {d[:8]}  "
                              f"{r['score_result']}/{r['score_total']} ({r['score_fraction']:.3f})", flush=True)
                    else:
                        print(f"[{n}/{n_todo}] FAIL {r['seconds']:6.1f}s  {s} inst{i} {d[:8]}  :: "
                              f"{r.get('error', '')[:160]}", flush=True)
        print(f"graded in {(time.time() - t0) / 60:.1f}m", flush=True)

    doc = _assemble(docs)
    b = doc["comet"]
    if b["mean_score_fraction"] is not None:
        print(f"\ncomet: trials={b['n_trials']} scored={b['n_scored']} "
              f"mean={b['mean_score_fraction']:.3f} (old eval on the same instances: "
              f"{b['mean_previous_eval_fraction_same_instances']:.3f})")
    else:
        print("\ncomet: nothing scored")
    for task, insts in b["tasks"].items():
        for k, e in insts.items():
            st = e.get("regrade_status") or "?"
            pe = e.get("previous_eval") or {}
            line = f"  {task:<10} {k:<11} {st:<13}"
            if e["score_fraction"] is not None:
                line += f" new {e['score_result']}/{e['score_total']} ({e['score_fraction']:.3f})"
            if pe.get("score_total"):
                line += f"   old {pe['score_result']}/{pe['score_total']} ({pe['score_fraction']:.3f})"
            if st not in ("ok", "no_document"):
                line += f"  :: {e.get('error', '')[:100]}"
            print(line)
    print("wrote regrade_report/comet_regraded_dictionary.json / .csv")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
