# Knows regrade — 2026-08-26

Every canonical stored trajectory under `results/` re-scored against the current
Knows evaluators (submodule `2dc17b2`).

## Scope

469 canonical trials = one per (observation mode, model, split, instance), taking
the latest run and excluding `_`-prefixed (superseded) directories.
**459 graded, 10 ungradable.**

Gemini carries no rows: every `final_axt/gemini` directory is `_`-prefixed and the
`final_axt_ss/gemini` splits are empty. Comet rows come from `comet_results/`
(previous-evaluator scores, no document ids) — but the documents themselves are
still on the benchmark Drive, and the ones reachable by the evaluator service
account have been re-graded: see **Comet (documents only)** below. Atlas has no
trajectories in this repo.

## Run this yourself

Order matters; every step reads the one before it.

```bash
python regrade_report/batch_regrade.py --jobs 8      # re-grade (resumable)
python regrade_report/aggregate_scores.py            # -> scores_by_checkpoint.csv
python regrade_report/build_report.py                # -> report_data.json
python regrade_report/run_stats.py                   # -> run_stats.json
python regrade_report/make_dictionary.py             # -> checkpoint_dictionary.*
```

`batch_regrade.py` expects `manifest.json` beside it (rebuild it by enumerating
`results/**/summary_info.json`; see the scoping rule above).

### The working-directory trap

`batch_regrade.py` runs every regrade with `cwd = browsergym/knows`. This is
load-bearing, not incidental. The evaluators for `docs_11`, `docs_37`,
`slides_26` and `slides_51` build their gold-data paths from
`get_base_path()`, which returns `os.getcwd()`. Graded from the repo root they
silently lose their gold files and score near-zero — `slides_26` instance 2
scored 0/165 that way versus 98/165 correctly. Only `docs_37` fails loudly; the
other three degrade quietly. **Do not run `scripts/regrade_trial.py` from the
repo root.**

Parallel workers run with the Playwright share fallback disabled so they never
contend over a browser. Trials that 403 on the Drive-API share need a serial
repair pass with the fallback on:

```bash
cd browsergym/knows && python ../../scripts/regrade_trial.py --no-auto-prompt <abs_trial_dir>
```

## Files

| File | What it is |
|---|---|
| `knows_regrade_scorecard.html` | The report: per task / instance / model / checkpoint |
| `checkpoint_dictionary.json` | What CP1..CPn mean per task+instance — names, point weights, evaluator steps |
| `checkpoint_dictionary.csv` | Same, flattened one row per evaluator step |
| `scores_by_checkpoint.csv` | One row per trial × checkpoint (the analysis table) |
| `scores_by_trial.json` | One record per trial with its nested checkpoints |
| `run_stats.json` | Roll-ups, old-vs-new deltas, step-category census, ungradable list |
| `regrade_progress.jsonl` | Per-trial regrade outcome, timing and error |

## The 10 ungradable trials

Not model failures — no Workspace document was ever created, so there is nothing
to grade. Eight crashed during setup with `n_steps = 0`; two lost authentication
after two steps. They are reported as `n/a`, never as zero. The full list is in
`run_stats.json` under `ungradable`.

| `pre_regrade_scores_backup.tar.gz` | The `task_info.json` / `summary_info.json` files as they stood **before** the regrade, for old-vs-new comparison |

## Atlas (documents only)

Atlas has no trajectories here, only finished documents (links in `atlas_docs.md`).
`grade_atlas.py` grades them with the current evaluators and writes
`atlas_dictionary.json` / `.csv` in the `baseline_dictionary` shape under the key
`atlas`, plus per-step detail in `atlas_grades/` and logs in `atlas_logs/`.

```bash
python regrade_report/grade_atlas.py --jobs 4        # resumable; --force to re-grade
python regrade_report/grade_atlas.py --assemble-only # rebuild the dictionary from atlas_grades/
```

Instances are mapped from the Drive titles (`Atlas_<Family>_<split>_Instance_<n>`,
verified with the Drive API). The documents are owned by the benchmark Google account;
most were already readable by the evaluator service account. Ones that 404 for it
(Slides-17 ×5 and Sheets-28 instance 4 on 2026-08-30) were shared with
`share_workspace_via_ui_standalone` (the same Playwright Share-dialog fallback
`run_evaluator.py` uses) before grading. Sheets-2 and Slides-51 instance 3 were never
provided.

Checkpoints graded purely from `browsing_history` (Docs-5 CP1, Docs-11 CP4, Sheets-6 CP3,
Sheets-7 CP5 — CP6 on instance 4 —, Sheets-25 CP4, Sheets-38 CP3, Slides-30 CP4) are 0 for
Atlas by construction and are flagged `requires_browsing_history` rather than removed.
Checkpoints that are only *partly* history-bound (Docs-31 CP2, Sheets-10 CP2/CP4, Sheets-45
CP1, Sheets-55 CP2, Slides-20 CP4, Slides-29 CP2/CP3, Slides-39 CP1/CP3) are not flagged; the
unreachable steps are listed in `browsing_history_steps` and their points in
`browsing_history_points`. The tables live in `grade_atlas.py` (`BROWSING_HISTORY_CPS`,
`..._BY_INSTANCE`, `BROWSING_HISTORY_STEPS`, `BROWSING_HISTORY_POINTS`). Neither step
categories nor a static grep for `browsing_history` are reliable ways to find them (Sheets-25
and Sheets-10 read it under another name): after grading, scan the step details for
"No browsing history provided".

Two grading traps `grade_atlas.py` now handles:

* **Sheets API quota.** The Sheets API allows 60 reads/min/user and the evaluators call
  `execute()` bare, so `--jobs 5` produced 429s that the evaluators swallowed as
  "No data found in spreadsheet" — a silent 0. The child now forces
  `num_retries=6` on every googleapiclient request, and `_run_child` marks a grade
  *failed* (so it is re-run, never trusted) if its log still shows a 429, or a 403/404
  on the workspace doc itself. Use `--jobs 3` or lower.
* **Slides-30 needs `client_doc_id`.** Its evaluator raises "client_doc_id is required"
  without the client-list Google Doc linked from `task.md`; `grade_atlas.py` parses it
  from `task.md`. `batch_regrade.py` / `task.py` never pass it, which is why every other
  model shows a 1-pt "Evaluation Error" placeholder for Slides-30 on the scorecard.

Entries `sync_dictionaries.py` carried over from the published page
(`source: "previous_run"`, currently Docs-5 and Docs-11) are preserved verbatim by
`grade_atlas.py`; the document-only regrades for those stay in `atlas_grades/`.

## Comet (documents only)

Like Atlas, Comet's trajectories are not in this repo — but its finished documents
are still on the benchmark Drive (owner `agentbenchmark@gmail.com`), titled
`Comet_<Family>_<split>_Instance_<n>` with variants (`Comet Docs 5 Instance 5`,
`Comet_Doc1_Instance1`, `..._Attempt_2` / `..._Run_2` re-runs, `(Updated)` /
`[Updated]` copies). `grade_comet.py` finds them (`--discover`, cached in
`comet_docs.json`; sources: Drive search **as the service account**, the
`workspace_doc_id` fields in `comet_results/slides_17_results.json`, and an
optional `comet_docs.md` in the `atlas_docs.md` link format), grades them exactly
like `grade_atlas.py` grades Atlas (documents only, `browsing_history=[]`, same
working-directory and Sheets-quota rules, `--jobs 3`), and writes
`comet_regraded_dictionary.json` / `.csv` (key `comet`, atlas shape) plus
per-document grades in `comet_grades/` and logs in `comet_logs/`.

```bash
python regrade_report/grade_comet.py --discover      # refresh comet_docs.json
python regrade_report/grade_comet.py --jobs 3        # resumable; --force to re-grade
python regrade_report/grade_comet.py --assemble-only # rebuild the dictionary only
```

Status 2026-08-30 (after the user pasted the remaining links into `comet_docs.md`):
**105 of 110 instances re-graded** (mean 0.598 new-eval vs 0.680 old-eval on the same
instances). The 5 still `no_document`: sheets_45 instances 1/2/3/5 (their pasted links
404 for both the service account and the API share tier — re-share them with the
service account or fix the links) and slides_26 instance 1 (its line in `comet_docs.md`
duplicated the instance-3 link; discovery trusts the document title over the paste
position, so the deck was re-slotted to instance 3 and instance 1 has no document).
Those keep the old-eval scores (`previous_eval` in the dictionary, `old eval` tag on
the page). To add them: fix the links in `comet_docs.md`, re-run `--discover`, then grade.

Things `grade_comet.py` handles that `grade_atlas.py` did not:

* **Same-instance documents must not grade in parallel.** Several evaluators write
  scratch files into the instance's own task folder (docs_1:
  `data/cropped_images/`), so the canonical and an alternate document of the same
  (split, instance) graded concurrently clobber each other; work is grouped per
  (split, instance) and each group's documents run sequentially.
* **Duplicate documents.** The newest copy is canonical except where
  `CANONICAL_OVERRIDE` says otherwise: the reported `comet_results` scores match the
  **04-29** sheets_2 documents exactly when re-graded (113/127, 91/99, 106/114,
  131/169, 90/113), so those are canonical and the far-worse 05-08 copies are
  alternates. docs_1 keeps the newest (05-04 `Run_2`/`Attempt_2`) set — the
  old-eval position details match it. All non-canonical grades are kept under
  `alternates`.
* **sheets_2 CP8 "Website Visit Validation"** is browsing-history-only and was
  missing from `BROWSING_HISTORY_CPS` (Atlas never provided sheets_2); it is now
  flagged there. Note the *old* Comet grades DID have Comet's browsing history for
  docs_5, docs_31, sheets_45, sheets_55, slides_20, slides_29, slides_30 and
  slides_39 — so history-bound checkpoints are not comparable old-vs-new (e.g.
  Slides-29's ~25-point drops are mostly its 11 history points plus stricter car
  checks).

The page merge is the same flow as Atlas with `--agent comet`
(`merge_atlas_into_page.py --agent comet --from=<published page.html>`): regraded
instances get doc state `ok` → tagged **docs only**; `no_document` instances keep
the old-eval values → tagged **old eval** (per instance, no longer per row).
`--take-prev-run Docs-11:1` was used once: that cell's hand-entered old-eval
carry-over is superseded by a real document regrade.

To push new Atlas grades to the published scorecard, start from the *published*
page (it is the record for hand-entered rows), never from a dictionary alone:

```bash
python regrade_report/merge_atlas_into_page.py --from=<published page.html>   # -> knows_regrade_scorecard.merged.html
python regrade_report/make_editable.py --from=regrade_report/knows_regrade_scorecard.merged.html
# then republish knows_regrade_scorecard.html to the existing artifact URL
```

The merge only writes Atlas rows the page has not hand-entered (`prev run`) and
refuses any instance whose checkpoint schema differs from the page's — except an
instance whose page schema is the evaluator-crash placeholder (one 1-pt "Evaluation
Error" checkpoint) with no hand-entered row: there it adopts the real schema, keeps
Comet's old-eval total in CP1 and blanks the other model rows (Slides-30).
