"""Fold regraded document-only rows (Atlas, Comet) into a published scorecard page.

The published page is the record for hand-entered results, so it is the *input*
here, never the dictionary alone: read the page's state, write the agent's row
(``rows`` entry ``["atlas","atlas",...]`` or ``["comet","comet",...]``) for every
dictionary entry this pipeline actually regraded (``source != "previous_run"``,
``regrade_status == "ok"``), and emit a new page with the same CSS/JS and the
merged state. Then render + publish it with ``make_editable.py --from=<merged page>``.

``--agent atlas`` (default) reads ``atlas_dictionary.json``; ``--agent comet`` reads
``comet_regraded_dictionary.json`` (from ``grade_comet.py``). A Comet instance the
regrade could not grade (``regrade_status == "no_document"``) is left exactly as the
page has it -- the old-evaluator score, doc state ``unknown`` -- which the page
renders with the ``old eval`` tag; regraded Comet instances get doc state ``ok`` and
the ``docs only`` tag.

Rules:
  * a row the page tags ``prev run`` (``m[ri]`` true) is never touched -- the page wins;
  * the page's checkpoint schema (index + max points) must match the dictionary's,
    otherwise that instance is skipped and reported instead of silently misaligned --
    with one exception: an instance whose page schema is the evaluator-crash placeholder
    (a single 1-pt "Evaluation Error" checkpoint, e.g. Slides-30, whose evaluator needs a
    client_doc_id the regrade never passed) and has no hand-entered row adopts the
    dictionary's real schema; the other model rows become "no value yet" (their document
    state is kept) and Comet's old-eval total stays in CP1, as elsewhere on the page;
  * ``nh`` (the ‡ "scored only from browsing history" marker) is set from the
    dictionary's ``requires_browsing_history`` flag.

    python regrade_report/merge_atlas_into_page.py --from=<published page.html> \
        [--agent atlas|comet] [--out=<merged page.html>] [--dry-run]
"""
import argparse, json, re, sys
from pathlib import Path

SP = Path(__file__).resolve().parent
AGENTS = {"atlas": ("atlas_dictionary.json", "atlas"),
          "comet": ("comet_regraded_dictionary.json", "comet")}
STATE_RE = re.compile(r'(<script id="state" type="application/json">)(.*?)(</script>)', re.S)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="src", required=True, help="published page .html")
    ap.add_argument("--agent", choices=sorted(AGENTS), default="atlas")
    ap.add_argument("--take-prev-run", action="append", default=[], metavar="TASK:INST",
                    help="overwrite this hand-entered ('prev run') page row with the regraded "
                         "value anyway, e.g. Docs-11:1 -- use when the hand-entered value is "
                         "just an old-eval carry-over that this regrade supersedes")
    ap.add_argument("--out", default=str(SP / "knows_regrade_scorecard.merged.html"))
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    html = Path(a.src).read_text()
    m = STATE_RE.search(html)
    if not m:
        sys.exit(f"no state block in {a.src}")
    state = json.loads(m.group(2))
    agent = a.agent
    dict_file, dict_key = AGENTS[agent]
    ri = next(i for i, r in enumerate(state["rows"]) if r[0] == agent and r[1] == agent)
    atlas = json.loads((SP / dict_file).read_text())[dict_key]

    by_task = {t["t"]: t for t in state["tasks"]}
    applied, unchanged, skipped, reschema = [], [], [], []
    for task, insts in atlas["tasks"].items():
        for _, e in insts.items():
            tag = f'{task} inst {e["instance"]}'
            if e.get("source") == "previous_run" or e.get("regrade_status") != "ok":
                skipped.append((tag, f'source={e.get("source")} status={e.get("regrade_status")}'))
                continue
            t = by_task.get(task)
            inst = next((i for i in (t["i"] if t else []) if i["n"] == e["instance"]), None)
            if inst is None:
                skipped.append((tag, "task/instance not on the page")); continue
            if inst["m"][ri]:
                if f'{task}:{e["instance"]}' in a.take_prev_run:
                    print(f"  take  {tag:<18} overwriting hand-entered row (--take-prev-run)")
                else:
                    skipped.append((tag, "page row is tagged 'prev run' (hand-entered) -- page wins")); continue
            cps = e["checkpoints"]
            page_schema = [(c[0], c[2]) for c in inst["s"]]
            dict_schema = [(c["index"], c["max_points"]) for c in cps]
            if (page_schema != dict_schema and [tuple(c) for c in inst["s"]] == [(1, "Evaluation Error", 1)]
                    and not any(inst["m"])):
                n = len(cps)
                inst["s"] = [[c["index"], c["name"], c["max_points"]] for c in cps]
                for r_i, row in enumerate(state["rows"]):
                    keep = inst["v"][r_i][0] if (row[1] == "comet" and agent != "comet") else None
                    inst["v"][r_i] = [keep] + [None] * (n - 1)
                    if inst["nh"][r_i]:
                        inst["nh"][r_i] = [False] * n
                reschema.append((tag, page_schema, dict_schema))
                page_schema = dict_schema
            if page_schema != dict_schema:
                skipped.append((tag, f"schema mismatch page={page_schema} dict={dict_schema}")); continue
            new_v = [c["result"] for c in cps]
            new_nh = [bool(c.get("requires_browsing_history")) for c in cps]
            if inst["v"][ri] == new_v and inst["d"][ri] == "ok" and inst["nh"][ri] == new_nh:
                unchanged.append(tag); continue
            applied.append((tag, inst["v"][ri], new_v))
            inst["v"][ri] = new_v; inst["d"][ri] = "ok"; inst["m"][ri] = False; inst["nh"][ri] = new_nh

    for tag, old, new in reschema:
        print(f"  schema {tag:<17} placeholder {old} -> {new} (other rows blanked, Comet total kept in CP1)")
    for tag, old, new in applied:
        print(f"  set   {tag:<18} {old} -> {new}")
    for tag in unchanged:
        print(f"  same  {tag}")
    for tag, why in skipped:
        print(f"  skip  {tag:<18} {why}")
    print(f"[{agent}] applied={len(applied)} unchanged={len(unchanged)} skipped={len(skipped)} reschema={len(reschema)}")
    if a.dry_run:
        print("(dry run -- nothing written)"); return 0
    out = html[:m.start(2)] + json.dumps(state, separators=(",", ":")) + html[m.end(2):]
    Path(a.out).write_text(out)
    print(f"wrote {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
