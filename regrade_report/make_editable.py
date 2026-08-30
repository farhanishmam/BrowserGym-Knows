"""Render the scorecard as an EDITABLE artifact.

The page carries its own data as JSON, renders itself from it, and saves new
versions of itself through the `artifact` capability. Every instance table shows
the same seven rows in a fixed order, whether or not a run exists for that cell,
so new results can be typed straight in.
"""
import json, html, re
from pathlib import Path

SP = Path(__file__).resolve().parent
OUT = SP / "report"
FAM_LABEL = {"docs": "Docs", "sheets": "Sheets", "slides": "Slides"}

# the seven fixed rows, in this order, in every table
ROWS = [("final_axt", "gpt", "AXT", "GPT-5.5"),
        ("final_axt", "deepseek", "AXT", "DeepSeek"),
        ("final_axt", "claude", "AXT", "Opus-4.7"),
        ("final_axt_ss", "gpt", "AXT + SS", "GPT-5.5"),
        ("final_axt_ss", "claude", "AXT + SS", "Opus-4.7"),
        ("comet", "comet", "AI Browser", "Comet"),
        ("atlas", "atlas", "AI Browser", "Atlas")]

def slug(s): return re.sub(r"[^a-z0-9]+", "-", str(s).lower()).strip("-")

def state_from_page(path):
    """Recover the canonical state from a published page (keeps viewer edits)."""
    t = Path(path).read_text()
    m = re.search(r'<script id="state" type="application/json">(.*?)</script>', t, re.S)
    if not m: raise SystemExit(f"no state block in {path}")
    return json.loads(m.group(1))


def repair(state):
    """Apply the prev-run rule to rows entered before the fix landed."""
    n = 0
    for t in state["tasks"]:
        for i in t["i"]:
            for ri, flagged in enumerate(i["m"]):
                if flagged and i["d"][ri] != "ok":
                    i["d"][ri] = "ok"; n += 1
    return n


def build_state():
    rep = json.loads((OUT / "report_data.json").read_text())
    st = json.loads((OUT / "run_stats.json").read_text())
    tasks = []
    for task, tv in rep.items():
        insts = []
        for inst, iv in tv["instances"].items():
            by = {(r["obs"], r["model"]): r for r in iv["rows"]}
            schema = [[c["index"], c["name"], c["total"]] for c in iv["schema"]]
            vals, states, manual = [], [], []
            for (obs, model, _, _) in ROWS:
                r = by.get((obs, model))
                if r is None:
                    vals.append([None] * len(schema)); states.append("none"); manual.append(False)
                    continue
                row = []
                for i, c in enumerate(r["cps"]):
                    row.append(None if c is None else c["result"])
                while len(row) < len(schema): row.append(None)
                vals.append(row)
                ds = r.get("doc_state", "unknown")
                if r["total_result"] is None: ds = "missing"
                states.append(ds); manual.append(False)
            insts.append({"n": int(inst), "s": schema, "v": vals, "d": states, "m": manual,
                          "nh": [[bool(c.get("no_history")) if c else False for c in
                                  (by.get((o, m2), {}).get("cps") or [])] for (o, m2, _, _) in ROWS]})
        tasks.append({"t": task, "f": tv["family"], "i": insts})
    return {"tasks": tasks,
            "rows": [[o, m, ol, ml] for (o, m, ol, ml) in ROWS],
            "meta": {"commit": st["evaluator_commit"], "n_ok": st["n_ok"],
                     "n_fail": st["n_fail"], "n_empty": st["n_empty"],
                     "n_multi": st["n_multi"], "n_switched": st["n_switched"],
                     "n_manifest": st["n_manifest"]}}

def main():
    import sys
    src = None
    for a in sys.argv[1:]:
        if a.startswith("--from="): src = a.split("=", 1)[1]
    if src:
        state = state_from_page(src)
        fixed = repair(state)
        print(f"rebuilt from {src} (repaired {fixed} carried-over row(s))")
    else:
        state = build_state()
    css = (SP / "css.py").read_text().split('CSS = """', 1)[1].rsplit('"""', 1)[0]
    css += EXTRA_CSS
    app = APP_JS
    doc = f'''<title>Knows Regrade Scorecard</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500&family=IBM+Plex+Sans:wght@400;500;600&family=IBM+Plex+Serif:wght@600&display=swap">
<style id="css">{css}</style>
<div id="app-root"></div>
<script id="state" type="application/json">{json.dumps(state, separators=(",", ":"))}</script>
<script id="app">{app}</script>'''
    p = SP / "knows_regrade_scorecard.html"
    p.write_text(doc)
    print(f"wrote {p} ({p.stat().st_size/1024:.0f} KB)")
    n = sum(len(i["s"]) * 7 for t in state["tasks"] for i in t["i"])
    print(f"tasks={len(state['tasks'])} instances={sum(len(t['i']) for t in state['tasks'])} editable cells={n}")

EXTRA_CSS = """
/* ---------- editing ---------- */
.bar-save{position:sticky; top:0; z-index:20; display:flex; align-items:center; gap:12px;
  padding:10px 14px; margin:0 0 18px; background:var(--surface);
  border:1px solid var(--rule); border-radius:10px; box-shadow:var(--shadow)}
.bar-save .msg{font-size:13px; color:var(--ink-2); flex:1}
.bar-save .msg b{color:var(--ink)}
button.act{font:600 13px/1 "IBM Plex Sans",sans-serif; padding:9px 15px; border-radius:7px;
  border:1px solid var(--accent); background:var(--accent); color:#fff; cursor:pointer}
button.act[disabled]{opacity:.4; cursor:default}
button.ghost{background:transparent; color:var(--ink-2); border-color:var(--rule-2)}
td.c[contenteditable]{cursor:text; outline:none}
td.c[contenteditable]:focus{box-shadow:inset 0 0 0 2px var(--accent); background:var(--surface)}

td.bad{box-shadow:inset 0 0 0 2px var(--crit)}
.tag.prev{border-color:var(--accent); color:var(--accent-2)}
.ro-note{font-size:12.5px; color:var(--ink-3)}
"""

APP_JS = r"""
(function(){
"use strict";
var S = JSON.parse(document.getElementById('state').textContent);
var FAM = {docs:'Docs', sheets:'Sheets', slides:'Slides'};
var MARK = {empty:'∗', missing:'†', none:''};
var WHY = {empty:'the document exists but is completely empty — no text, images, cells or slide content',
           missing:'no document was ever created; the episode failed before the agent produced one',
           none:'no run exists for this cell'};
var dirty = false, canWrite = null, artifactNs = null;

function esc(s){ return String(s).replace(/[&<>"]/g, function(c){
  return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]; }); }
function slug(s){ return String(s).toLowerCase().replace(/[^a-z0-9]+/g,'-').replace(/^-|-$/g,''); }
function bucket(fr){ if(fr===null||fr===undefined) return 'na';
  if(fr<=0) return 'z'; return 's'+Math.min(7, Math.floor(fr*6.999)+1); }

function rowTotals(inst, ri){
  var v = inst.v[ri], s = inst.s, got=0, max=0, any=false;
  for (var i=0;i<s.length;i++){ max += s[i][2]; if (v[i]!==null&&v[i]!==undefined){ got+=v[i]; any=true; } }
  return {got:any?got:null, max:max};
}

function render(){
  var nav = '', secs = '', groups = {docs:[], sheets:[], slides:[]};
  S.tasks.forEach(function(t){ (groups[t.f]||(groups[t.f]=[])).push(t); });
  ['docs','sheets','slides'].forEach(function(f){
    if(!groups[f]||!groups[f].length) return;
    nav += '<div class="navgroup"><p class="navhead">'+FAM[f]+'</p><div class="navlinks">' +
      groups[f].map(function(t){ return '<a href="#'+slug(t.t)+'">'+esc(t.t)+'</a>'; }).join('') +
      '</div></div>';
  });
  S.tasks.forEach(function(t){
    var tables = t.i.map(function(inst){
      var head = inst.s.map(function(c){ return '<th class="cp" title="'+esc(c[1])+'">CP'+c[0]+'</th>'; }).join('');
      var mx = inst.s.map(function(c){ return '<td class="mx">'+c[2]+'</td>'; }).join('');
      var body = '', last = null;
      S.rows.forEach(function(r, ri){
        var oc = '';
        if (r[2] !== last){
          var span = S.rows.filter(function(x){ return x[2]===r[2]; }).length;
          oc = '<th rowspan="'+span+'" class="obs">'+esc(r[2])+'</th>';
          last = r[2];
        }
        var ds = inst.d[ri], mark = MARK[ds]||'', nh = inst.nh[ri]||[];
        var cells = inst.s.map(function(c, ci){
          var val = inst.v[ri][ci];
          var cls = 'c', txt, title = esc(c[1]);
          if (nh[ci] && val===0){ cls+=' flag'; txt='‡';
            title += ': scored only from browsing history, which a documents-only grade (Atlas, re-graded Comet) cannot supply'; }
          else if (val===null||val===undefined){
            if (mark){ cls+=' flag'; txt=mark; title += ' — '+WHY[ds]; }
            else { cls+=' na'; txt='–'; title += ' — no value yet'; }
          } else if (mark && val===0){ cls+=' flag'; txt=mark; title += ' — '+WHY[ds]; }
          else { cls+=' '+bucket(c[2]?val/c[2]:null); txt=val; title += ': '+val+'/'+c[2]; }

          return '<td class="'+cls+'" title="'+title+'" data-t="'+esc(t.t)+'" data-i="'+inst.n+
                 '" data-r="'+ri+'" data-c="'+ci+'" data-max="'+c[2]+
                 '" contenteditable="true" inputmode="numeric">'+txt+'</td>';
        }).join('');
        var tt = rowTotals(inst, ri), tcls='tot', ttxt;
        if (tt.got===null){ tcls+= mark?' flag':' na'; ttxt = mark||'n/a'; }
        else if (mark && tt.got===0){ tcls+=' flag'; ttxt=mark; }
        else { tcls+=' '+bucket(tt.max?tt.got/tt.max:null); ttxt=tt.got; }
        // Comet: instances re-graded from the finished document carry doc state 'ok'
        // (merge_atlas_into_page.py --agent comet); the rest still show the old-evaluator
        // score. A hand-entered row gets only its 'prev run' tag.
        var tag = r[1]==='comet' ? (inst.m[ri] || ds==='none' ? '' : ds==='ok' ? ' <span class="tag">docs only</span>'
                                                                              : ' <span class="tag">old eval</span>')
                : r[1]==='atlas' ? ' <span class="tag">docs only</span>' : '';
        var rm = mark ? '<span class="rowmark" title="'+WHY[ds]+'">'+mark+'</span>' : '';
        var ed = inst.m[ri] ? ' <span class="tag prev" title="entered from an earlier run; not re-graded by this pipeline">prev run</span>' : '';
        body += '<tr>'+oc+'<th class="mdl">'+esc(r[3])+rm+tag+ed+'</th>'+cells+
                '<td class="'+tcls+'" data-total="1">'+ttxt+'</td></tr>';
      });
      return '<figure class="inst"><figcaption>Instance '+inst.n+'</figcaption><div class="scroll">'+
        '<table><thead><tr><th class="obs"></th><th class="mdl"></th>'+head+'<th class="tot">Total</th></tr>'+
        '<tr class="maxrow"><th colspan="2">Max points</th>'+mx+'<td class="mx">'+
        inst.s.reduce(function(a,c){return a+c[2];},0)+'</td></tr></thead><tbody>'+body+'</tbody></table></div></figure>';
    }).join('');
    var legend = {};
    t.i.forEach(function(inst){ inst.s.forEach(function(c){
      (legend[c[0]]||(legend[c[0]]=[])).indexOf(c[1])<0 && legend[c[0]].push(c[1]); }); });
    var leg = Object.keys(legend).sort(function(a,b){return a-b;}).map(function(k){
      return '<li><span class="cpkey">CP'+k+'</span>'+esc(legend[k].join(' / '))+'</li>'; }).join('');
    secs += '<section class="task" id="'+slug(t.t)+'"><header class="taskhead"><h3>'+esc(t.t)+
      '</h3><p class="fam">'+(FAM[t.f]||'')+'</p></header>'+
      '<details class="legend"><summary>Checkpoint names</summary><ul>'+leg+'</ul></details>'+
      '<div class="insts">'+tables+'</div></section>';
  });

  var m = S.meta;
  var sw = ['z','s1','s2','s3','s4','s5','s6','s7'].map(function(k){
    return '<span class="sw" style="background:var(--'+k+')"></span>'; }).join('');
  document.getElementById('app-root').innerHTML =
    '<div class="wrap"><header class="mast"><p class="eyebrow">Knows benchmark · evaluator regrade</p>'+
    '<h1>Knows Regrade Scorecard</h1><p class="lede">Every stored agent trajectory re-scored against the '+
    'current evaluators, reported down to the individual checkpoint for each task, instance, model and '+
    'observation mode. Checkpoint cells are editable: type results from an earlier run and save — '+
    'those rows are tagged <b>prev run</b> to separate them from what this pipeline re-graded.</p>'+
    '<ul class="meta"><li><b>'+m.n_ok+'</b> trajectories re-graded</li><li><b>'+m.n_fail+
    '</b> ungradable</li><li>best of <b>'+m.n_multi+'</b> repeated runs</li>'+
    '<li>evaluators <b>'+esc(m.commit.split(' ')[0])+'</b></li></ul></header>'+
    '<div class="layout"><nav class="rail" aria-label="Tasks">'+nav+'</nav><main>'+
    '<div class="bar-save" id="savebar"><span class="msg" id="savemsg">Click any checkpoint cell to edit it.</span>'+
    '<button class="act ghost" id="revert" disabled>Revert</button>'+
    '<button class="act" id="save" disabled>Save</button></div>'+
    '<section class="block"><p class="scale"><span>Checkpoint fill = share of that checkpoint’s points earned</span>'+
    '<span class="swatches">'+sw+'</span><span>0 → 100%.</span></p>'+
    '<p class="scale"><span class="flagkey">∗</span><span>empty document</span>'+
    '<span class="flagkey">†</span><span>no document was ever created</span>'+
    '<span class="flagkey">‡</span><span>docs-only rows (Atlas, re-graded Comet): scored purely from browsing history</span></p>'+
    '<p class="scale"><span class="tag prev">prev run</span><span>score carried over from an earlier run '+
    'whose trajectory files are not in this repo, not re-graded here</span></p>'+
    '<p class="scale"><span class="tag">old eval</span><span>Comet: score from the previous evaluators '+
    '(comet_results/), document not available for re-grading</span>'+
    '<span class="tag">docs only</span><span>graded from the finished document only, no trajectory</span></p>'+
    secs+'</section></main></div></div>';
  wire();
}

function setDirty(v, msg){
  dirty = v;
  var s=document.getElementById('save'), r=document.getElementById('revert');
  if(s) s.disabled = !v || canWrite===false;
  if(r) r.disabled = !v;
  var el=document.getElementById('savemsg');
  if(el && msg) el.innerHTML = msg;
}

function wire(){
  document.querySelectorAll('td[contenteditable]').forEach(function(td){
    td.addEventListener('focus', function(){
      if (td.textContent.trim().length && !/^-?\d+$/.test(td.textContent.trim())) td.textContent='';
    });
    td.addEventListener('keydown', function(e){
      if(e.key==='Enter'){ e.preventDefault(); td.blur(); }
      if(e.key==='Escape'){ e.preventDefault(); render(); }
    });
    td.addEventListener('blur', function(){ commit(td); });
  });
  var s=document.getElementById('save'), r=document.getElementById('revert');
  if(s) s.addEventListener('click', save);
  if(r) r.addEventListener('click', function(){ location.reload(); });
  if (canWrite===false) readOnly();
}

function commit(td){
  var raw = td.textContent.trim();
  var t=td.dataset.t, inum=+td.dataset.i, ri=+td.dataset.r, ci=+td.dataset.c, max=+td.dataset.max;
  var task = S.tasks.filter(function(x){return x.t===t;})[0];
  var inst = task.i.filter(function(x){return x.n===inum;})[0];
  var prev = inst.v[ri][ci];
  var val;
  if (raw==='' || raw==='–' || raw===MARK.empty || raw===MARK.missing || raw==='‡') val = null;
  else {
    var n = parseInt(raw,10);
    if (isNaN(n) || n<0 || n>max){ td.classList.add('bad');
      setDirty(dirty, 'Value must be a whole number from <b>0</b> to <b>'+max+'</b>.'); return; }
    val = n;
  }
  td.classList.remove('bad');
  if (val===prev) return;
  inst.v[ri][ci] = val;
  inst.m[ri] = true;
  // the empty/missing-document findings describe the run stored in this repo;
  // a value carried over from an earlier run is not that run, so retire them
  if (inst.d[ri] !== 'ok') inst.d[ri] = 'ok';
  render();
  setDirty(true, 'Unsaved changes — edited rows are tagged <b>prev run</b>. '+
    '<b>Save</b> writes a new version everyone sees.');
}

function pageHtml(){
  var css = document.getElementById('css').textContent;
  var app = document.getElementById('app').textContent;
  var close = '</scr'+'ipt>';
  return '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'+
    '<meta name="viewport" content="width=device-width,initial-scale=1">\n'+
    '<title>Knows Regrade Scorecard</title>\n'+
    '<link rel="preconnect" href="https://fonts.googleapis.com">\n'+
    '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>\n'+
    '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500'+
    '&family=IBM+Plex+Sans:wght@400;500;600&family=IBM+Plex+Serif:wght@600&display=swap">\n'+
    '<style id="css">'+css+'</style>\n</head>\n<body>\n<div id="app-root"></div>\n'+
    '<script id="state" type="application/json">'+JSON.stringify(S)+close+'\n'+
    '<script id="app">'+app+close+'\n</body>\n</html>';
}

function save(){
  if (!artifactNs){ setDirty(true, 'Saving is not available in this view.'); return; }
  var btn=document.getElementById('save'); btn.disabled=true;
  setDirty(dirty, 'Saving…');
  artifactNs.publish(pageHtml()).then(function(){
    setDirty(false, 'Saved. Every open view reloads to this version.');
  })['catch'](function(e){
    var c = e && e.code;
    if (c==='conflict'){ setDirty(false, 'Someone else saved first — reloading to their version.'); return; }
    if (c==='not_writer' || c==='not_granted' || c==='not_declared'){ canWrite=false; readOnly(); return; }
    if (c==='too_large'){ setDirty(true, 'Too large to save.'); }
    else if (c==='rate_limited'){ setDirty(true, 'Saving too often — wait a moment and try again.'); }
    else setDirty(true, 'Could not save. Your edits are still here — try again.');
    btn.disabled=false;
  });
}

function readOnly(){
  document.querySelectorAll('td[contenteditable]').forEach(function(td){
    td.removeAttribute('contenteditable'); });
  var b=document.getElementById('savebar');
  if(b) b.innerHTML = '<span class="msg ro-note">This is a read-only view — scores can be read but not edited.</span>';
}

render();
if (window.claude && window.claude.use){
  window.claude.use('artifact').then(function(ns){
    artifactNs = ns; canWrite = !!ns;
    if (!ns) readOnly();
  })['catch'](function(){ canWrite=false; readOnly(); });
} else { canWrite=false; readOnly(); }
})();
"""

if __name__ == "__main__":
    main()
