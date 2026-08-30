"""Render the Knows regrade scorecard to a self-contained HTML artifact."""
import json, html, re, sys
from pathlib import Path
from collections import defaultdict

sys.path.insert(0, str(Path(__file__).resolve().parent))
from css import CSS

SP = Path(__file__).resolve().parent
OUT = SP / "report"
FAM_LABEL = {"docs": "Docs", "sheets": "Sheets", "slides": "Slides"}
MARK = {"empty": "&lowast;", "missing": "&dagger;"}
NOHIST = "&Dagger;"  # scored only from browsing history, which Atlas cannot supply
WHY = {"empty": "the document exists but is completely empty \u2014 no text, images, cells or slide content",
       "missing": "no document was ever created; the episode failed before the agent produced one"}
SPLIT_TASK = {"docs": "Docs", "sheets": "Sheets", "slides": "Slides"}

def esc(s): return html.escape(str(s))
def slug(s): return re.sub(r"[^a-z0-9]+", "-", str(s).lower()).strip("-")

def bucket(fr):
    if fr is None: return "na"
    if fr <= 0: return "z"
    return "s%d" % min(7, int(fr * 6.999) + 1)

def pct(x): return f"{x*100:.1f}%"

# ---------------------------------------------------------------- sections
def masthead(st):
    ov = st["old_vs_new"]
    return f'''<header class="mast">
<p class="eyebrow">Knows benchmark &middot; evaluator regrade</p>
<h1>Knows Regrade Scorecard</h1>
<p class="lede">Every stored agent trajectory re-scored against the current
evaluators, reported down to the individual checkpoint for each task, instance,
model and observation mode.</p>
<ul class="meta">
<li><b>{st["n_ok"]}</b> trajectories re-graded</li>
<li><b>{st["n_fail"]}</b> ungradable</li>
<li>best of <b>{st["n_multi"]}</b> repeated runs</li>
<li>evaluators <b>{esc(st["evaluator_commit"].split()[0])}</b></li>
<li><b>{ov["changed"]}</b> scores changed &middot; <b>{ov["same"]}</b> unchanged</li>
</ul></header>'''

def tiles(st):
    ov = st["old_vs_new"]
    t = []
    t.append(f'''<div class="card tile"><p class="k">Re-graded</p>
<p class="v">{st["n_ok"]}</p><p class="n">of {st["n_manifest"]} canonical trials</p></div>''')
    t.append(f'''<div class="card tile"><p class="k">Scores changed</p>
<p class="v">{ov["changed"]}</p><p class="n">{pct(ov["changed"]/max(1,ov["changed"]+ov["same"]))} of comparable trials</p></div>''')
    t.append(f'''<div class="card tile"><p class="k">Points, old &rarr; new</p>
<p class="v">{pct(ov["new_pct"])}</p><p class="n">was {pct(ov["old_pct"])} under the previous evaluators</p></div>''')
    t.append(f'''<div class="card tile"><p class="k">Checkpoint rows</p>
<p class="v">{st["n_cp_rows"]}</p><p class="n">across {st["n_tasks"]} tasks &times; {st["n_instances"]} instances</p></div>''')
    return f'<div class="tiles">{"".join(t)}</div>'

def rollup(st):
    rows = []
    for r in st["rollup"]:
        cls = " stale" if (r["stale"] or r.get("partial")) else ""
        note = (' <span class="tag">old eval</span>' if r["stale"]
                else ' <span class="tag">docs only</span>' if r.get("partial") else "")
        rows.append(f'''<div class="rrow{cls}">
<span class="rl">{esc(r["obs_label"])}</span>
<span class="rm">{esc(r["model_label"])}{note}</span>
<span class="bar"><span style="width:{r["pct"]*100:.1f}%"></span></span>
<span class="rv"><b>{pct(r["pct"])}</b> &middot; {r["points"]}/{r["max"]}</span></div>''')
    return f'<div class="card rollup">{"".join(rows)}</div>'

def notes(st):
    n = st["n_fail"]
    return f'''<div class="notes">
<div class="card note crit"><span class="dot"></span><div>
<h4>A working-directory bug was corrupting four task families</h4>
<p>Evaluators for <code>docs_11</code>, <code>docs_37</code>, <code>slides_26</code> and
<code>slides_51</code> resolve their gold-data paths through
<code>get_base_path() == os.getcwd()</code>. Graded from the repo root they silently
lose their gold files &mdash; <code>slides_26</code> instance&nbsp;2 scored
<b>0/165</b> that way versus <b>98/165</b> when graded correctly. Every trial in this
report was re-graded with the working directory set to
<code>browsergym/knows</code>.</p></div></div>
<div class="card note warn"><span class="dot"></span><div>
<h4>Atlas covers three tasks and is handicapped on two checkpoints</h4>
<p>Atlas has no trajectories &mdash; only finished documents, graded on
2026-08-29 with the current evaluators. It therefore appears on
<b>Docs-1, Docs-5 and Docs-11 only</b> (14 instances; Docs-5 instance 5 was never
provided). Because grading ran with an empty browsing history, the two checkpoints
scored purely from it &mdash; <b>Docs-5 CP1</b> and <b>Docs-11 CP4</b> &mdash; are zero by
construction, not by failure; they carry <b>&Dagger;</b>. Its Docs-5 recency checks were
also judged against the grading date rather than Atlas&rsquo;s May run date, which is
harsher than the other agents faced.</p></div></div>
<div class="card note warn"><span class="dot"></span><div>
<h4>Comet rows are not comparable</h4>
<p>The Comet results are the stored scores from <code>comet_results/</code>. They carry no
document ids, so they cannot be re-graded &mdash; they still reflect the
<em>previous</em> evaluators and are marked <span class="tag">old eval</span> throughout.
The checkpoints themselves were re-weighted since: Sheets-28 &ldquo;Table Structure and
Layout&rdquo; was worth <b>370</b> points then and <b>40</b> now. Cells where Comet&rsquo;s
maximum disagrees with the current one carry an amber outline. Atlas has no
trajectories in this repository at all.</p></div></div>
<div class="card note info"><span class="dot"></span><div>
<h4>Two kinds of zero are marked, not scored</h4>
<p>A zero can mean the agent tried and failed every checkpoint, or that it produced
nothing at all &mdash; very different results. Every document was fetched and measured,
so the two are separated here. <b>&lowast;</b> marks an <b>empty document</b>: it exists but
holds no text, images, cells or slide content ({st["n_empty"]} of them). <b>&dagger;</b> marks a
<b>document that was never created</b> ({n} trials &mdash; eight crashed during setup with
<code>n_steps = 0</code>, two lost authentication after two steps). Both replace the zero
in the cell, and neither is a model failure in the way a scored zero is.</p></div></div>
<div class="card note warn"><span class="dot"></span><div>
<h4>Each cell shows the best of its available runs</h4>
<p>Where a task was run more than once for the same model and mode, the
<b>highest-scoring</b> run is reported (ties fall back to the most recent). This affects
<b>{st["n_multi"]}</b> of {st["n_manifest"]} cells and changes the pick in
<b>{st["n_switched"]}</b> of them. Because every repeat run in the corpus belongs to
GPT-5.5 AXT or Opus-4.7 AXT+SS, only those two move &mdash; <b>+1.0pp</b> and <b>+0.7pp</b>
respectively; the other conditions have no reruns to choose from and are unchanged. Read
across models with that in mind. <code>run_selection_by_model.csv</code> records which run
was picked for every cell and what the alternatives scored.</p></div></div>
<div class="card note info"><span class="dot"></span><div>
<h4>Gemini has no live trajectories</h4>
<p>Every <code>final_axt/gemini</code> run directory is underscore-prefixed (the
superseded-run convention) and the <code>final_axt_ss/gemini</code> splits are empty, so
Gemini carries no row in this report.</p></div></div></div>'''

def swings(st):
    rows = []
    for s in st["top_swings"][:12]:
        d = s["delta"]
        cls = "up" if d > 0 else "down"
        rows.append(f'''<tr><td>{esc(s["task"])} &middot; inst {s["instance"]}</td>
<td>{esc(s["model"])}</td><td>{esc("AXT + SS" if s["obs"]=="final_axt_ss" else "AXT")}</td>
<td class="num">{esc(s["old"])}</td><td class="num">{esc(s["new"])}</td>
<td class="num {cls}">{d*100:+.0f} pp</td></tr>''')
    return f'''<div class="card" style="overflow-x:auto"><table class="plain">
<thead><tr><th>Task</th><th>Model</th><th>Mode</th><th style="text-align:right">Old</th>
<th style="text-align:right">New</th><th style="text-align:right">&Delta;</th></tr></thead>
<tbody>{"".join(rows)}</tbody></table></div>'''

def scale_legend():
    sw = "".join(f'<span class="sw" style="background:var(--{k})"></span>'
                 for k in ["z","s1","s2","s3","s4","s5","s6","s7"])
    return (f'<p class="scale"><span>Checkpoint fill = share of that checkpoint’s points earned</span>'
            f'<span class="swatches">{sw}</span><span>0 &rarr; 100%. '
            f'Every cell also prints its points, so colour never carries the value alone.</span></p>'
            f'<p class="scale"><span class="flagkey">&lowast;</span>'
            f'<span>the document is empty &mdash; no text, images, cells or slide content</span>'
            f'<span class="flagkey">&dagger;</span>'
            f'<span>no document was ever created; the episode failed first</span>'
            f'<span class="flagkey">&Dagger;</span>'
            f'<span>Atlas only: checkpoint scored purely from browsing history, which it cannot supply</span>'
            f'<span>All three replace a zero, which none of them is.</span></p>')

def task_sections(rep):
    by_fam = defaultdict(list)
    for task, tv in rep.items(): by_fam[tv["family"]].append(task)
    nav = []
    for fam in ("docs", "sheets", "slides"):
        if fam not in by_fam: continue
        links = "".join(f'<a href="#{slug(t)}">{esc(t)}</a>' for t in by_fam[fam])
        nav.append(f'<div class="navgroup"><p class="navhead">{FAM_LABEL[fam]}</p>'
                   f'<div class="navlinks">{links}</div></div>')

    secs = []
    for task, tv in rep.items():
        legend = {}
        for iv in tv["instances"].values():
            for s in iv["schema"]:
                legend.setdefault(s["index"], set()).add(s["name"])
        leg = "".join(f'<li><span class="cpkey">CP{i}</span>{esc(" / ".join(sorted(v)))}</li>'
                      for i, v in sorted(legend.items()))
        tables = []
        for inst, iv in tv["instances"].items():
            schema, rows = iv["schema"], iv["rows"]
            head = "".join(f'<th class="cp" title="{esc(s["name"])}">CP{s["index"]}</th>' for s in schema)
            mx = "".join(f'<td class="mx">{s["total"]}</td>' for s in schema)
            body, last = [], None
            for r in rows:
                oc = ""
                # group on the visible label: Comet and Atlas are both "AI Browser"
                # and must share one merged cell, not stack two identical ones
                if r["obs_label"] != last:
                    span = sum(1 for x in rows if x["obs_label"] == r["obs_label"])
                    oc = f'<th rowspan="{span}" class="obs">{esc(r["obs_label"])}</th>'
                    last = r["obs_label"]
                ds = r.get("doc_state", "unknown")
                mark = MARK.get(ds)
                why = WHY.get(ds, "")
                cells = []
                for i, c in enumerate(r["cps"]):
                    if c is None:
                        cells.append('<td class="c na">&ndash;</td>'); continue
                    fr = (c["result"] / c["total"]) if c["total"] else None
                    mm = " mm" if c.get("mismatch") else ""
                    # a zero earned by an empty document is not the same result as a
                    # zero earned by a real attempt -- show the mark, not the digit
                    if c.get("no_history") and c["result"] == 0:
                        cells.append(f'<td class="c flag" title="{esc(schema[i]["name"])}: '
                                     f'scored only from the agent\u2019s browsing history, which '
                                     f'Atlas cannot supply \u2014 0/{c["total"]} by construction">'
                                     f'{NOHIST}</td>')
                        continue
                    if mark and c["result"] == 0:
                        cells.append(f'<td class="c flag" title="{esc(schema[i]["name"])}: '
                                     f'0/{c["total"]} &mdash; {esc(why)}">{mark}</td>')
                        continue
                    cells.append(f'<td class="c {bucket(fr)}{mm}" title="{esc(schema[i]["name"])}: '
                                 f'{c["result"]}/{c["total"]}">{c["result"]}</td>')
                if r["total_result"] is None:
                    tot = (f'<td class="tot flag" title="{esc(WHY["missing"])}">'
                           f'{MARK["missing"]}</td>')
                elif mark and r["total_result"] == 0:
                    tot = f'<td class="tot flag" title="0/{r["total_points"]} &mdash; {esc(why)}">{mark}</td>'
                else:
                    tf = (r["total_result"]/r["total_points"]) if r["total_points"] else 0
                    tot = (f'<td class="tot {bucket(tf)}" title="{r["total_result"]}/'
                           f'{r["total_points"]} = {tf:.0%}">{r["total_result"]}</td>')
                tag = ' <span class="tag" title="graded by the previous evaluators">old</span>' if r["obs"] == "comet" else ""
                rowmark = (f'<span class="rowmark" title="{esc(why)}">{mark}</span>'
                           if mark else "")
                body.append(f'<tr>{oc}<th class="mdl">{esc(r["model_label"])}{rowmark}{tag}</th>'
                            f'{"".join(cells)}{tot}</tr>')
            tables.append(f'''<figure class="inst"><figcaption>Instance {inst}</figcaption>
<div class="scroll"><table>
<thead><tr><th class="obs"></th><th class="mdl"></th>{head}<th class="tot">Total</th></tr>
<tr class="maxrow"><th colspan="2">Max points</th>{mx}<td class="mx">{iv["max_total"]}</td></tr></thead>
<tbody>{"".join(body)}</tbody></table></div></figure>''')
        secs.append(f'''<section class="task" id="{slug(task)}">
<header class="taskhead"><h3>{esc(task)}</h3><p class="fam">{FAM_LABEL.get(tv["family"],"")}</p></header>
<details class="legend"><summary>Checkpoint names</summary><ul>{leg}</ul></details>
<div class="insts">{"".join(tables)}</div></section>''')
    return "".join(nav), "".join(secs)

def main():
    rep = json.loads((OUT / "report_data.json").read_text())
    st = json.loads((OUT / "run_stats.json").read_text())
    st["n_tasks"] = len(rep)
    st["n_instances"] = sum(len(v["instances"]) for v in rep.values())
    st["n_cp_rows"] = sum(len(iv["schema"]) * len(iv["rows"])
                          for v in rep.values() for iv in v["instances"].values())
    nav, secs = task_sections(rep)
    notes_html = notes(st)
    n_notes = {1: "One", 2: "Two", 3: "Three", 4: "Four", 5: "Five",
               6: "Six", 7: "Seven"}.get(notes_html.count("<h4>"), notes_html.count("<h4>"))

    doc = f'''<title>Knows Regrade Scorecard</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500&family=IBM+Plex+Sans:wght@400;500;600&family=IBM+Plex+Serif:wght@600&display=swap">
<style>{CSS}</style>
<div class="wrap">
{masthead(st)}
<div class="layout">
<nav class="rail" aria-label="Tasks">{nav}</nav>
<main>
<section class="block"><h2>Where the run landed</h2>
<p class="sub">Totals are points earned over points available, summed across every
graded instance for that model and observation mode.</p>
{tiles(st)}
<div style="height:14px"></div>
{rollup(st)}</section>

<section class="block"><h2>Read this before the numbers</h2>
<p class="sub">{n_notes} things materially affect how these scores should be interpreted.</p>
{notes(st)}</section>

<section class="block"><h2>Largest movements against the previous scores</h2>
<p class="sub">Trials whose score fraction moved most between the stored scores and this
re-grade. Movement in both directions is expected &mdash; the evaluators gained checkpoint
splits, tighter gating and failure categories.</p>
{swings(st)}</section>

<section class="block"><h2>Scores by task, instance, model and checkpoint</h2>
<p class="sub">One table per instance. Rows are observation mode and model; columns are the
instance&rsquo;s checkpoints. Hover any cell for the checkpoint name and its points.</p>
{scale_legend()}
{secs}</section>

<footer><p>Generated from <code class="mono">results/</code> by re-running each trial&rsquo;s
evaluator via <code class="mono">scripts/regrade_trial.py</code> against Knows submodule
<code class="mono">{esc(st["evaluator_commit"])}</code>. Full per-checkpoint data is in
<code class="mono">scores_by_checkpoint.csv</code>.</p></footer>
</main></div></div>'''
    p = OUT / "knows_regrade_scorecard.html"
    p.write_text(doc)
    print(f"wrote {p}  ({p.stat().st_size/1024:.0f} KB)")

if __name__ == "__main__":
    main()
