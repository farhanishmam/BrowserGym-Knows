CSS = """
:root{
  color-scheme: light;
  --plane:#f5f7f9; --surface:#ffffff; --surface-2:#fafbfc;
  --ink:#10151a; --ink-2:#4d5866; --ink-3:#7f8a97;
  --rule:#e3e7ec; --rule-2:#ccd4dd;
  --accent:#2a78d6; --accent-2:#1c5cab;
  --good:#0ca30c; --warn:#fab219; --crit:#d03b3b;
  --z:#edf0f3; --z-ink:#8c96a2;
  --s1:#cde2fb; --s2:#b7d3f6; --s3:#9ec5f4; --s4:#6da7ec;
  --s5:#3987e5; --s6:#256abf; --s7:#104281;
  --s-lo-ink:#12304f; --s-hi-ink:#ffffff;
  --s1i:var(--s-lo-ink); --s2i:var(--s-lo-ink); --s3i:var(--s-lo-ink); --s4i:var(--s-lo-ink);
  --s5i:var(--s-hi-ink); --s6i:var(--s-hi-ink); --s7i:var(--s-hi-ink);
  --shadow:0 1px 2px rgba(16,21,26,.05), 0 8px 24px -16px rgba(16,21,26,.28);
}
@media (prefers-color-scheme: dark){
  :root:not([data-theme="light"]){
    color-scheme: dark;
    --plane:#0b0d0f; --surface:#14181b; --surface-2:#191e22;
    --ink:#f2f5f8; --ink-2:#b4bfca; --ink-3:#818d9a;
    --rule:#242b31; --rule-2:#333c45;
    --accent:#3987e5; --accent-2:#6da7ec;
    --z:#1d2226; --z-ink:#79838f;
    --s1:#102f5a; --s2:#153f6d; --s3:#1c5cab; --s4:#2568bd;
    --s5:#3987e5; --s6:#6da7ec; --s7:#9ec5f4;
    --s-lo-ink:#eaf2fd; --s-hi-ink:#08203c;
    --s1i:var(--s-lo-ink); --s2i:var(--s-lo-ink); --s3i:var(--s-lo-ink);
    --s4i:var(--s-lo-ink); --s5i:var(--s-lo-ink);
    --s6i:var(--s-hi-ink); --s7i:var(--s-hi-ink);
    --shadow:0 1px 2px rgba(0,0,0,.5), 0 8px 24px -16px rgba(0,0,0,.8);
  }
}
:root[data-theme="dark"]{
  color-scheme: dark;
  --plane:#0b0d0f; --surface:#14181b; --surface-2:#191e22;
  --ink:#f2f5f8; --ink-2:#b4bfca; --ink-3:#818d9a;
  --rule:#242b31; --rule-2:#333c45;
  --accent:#3987e5; --accent-2:#6da7ec;
  --z:#1d2226; --z-ink:#79838f;
  --s1:#102f5a; --s2:#153f6d; --s3:#1c5cab; --s4:#2568bd;
  --s5:#3987e5; --s6:#6da7ec; --s7:#9ec5f4;
  --s-lo-ink:#eaf2fd; --s-hi-ink:#08203c;
  --s1i:var(--s-lo-ink); --s2i:var(--s-lo-ink); --s3i:var(--s-lo-ink);
  --s4i:var(--s-lo-ink); --s5i:var(--s-lo-ink);
  --s6i:var(--s-hi-ink); --s7i:var(--s-hi-ink);
  --shadow:0 1px 2px rgba(0,0,0,.5), 0 8px 24px -16px rgba(0,0,0,.8);
}

*{box-sizing:border-box}
body{
  margin:0; background:var(--plane); color:var(--ink);
  font-family:"IBM Plex Sans", ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif;
  font-size:15px; line-height:1.55; -webkit-font-smoothing:antialiased;
}
h1,h2,h3,h4{text-wrap:balance; margin:0}
a{color:var(--accent); text-decoration:none}
a:hover{text-decoration:underline}
:focus-visible{outline:2px solid var(--accent); outline-offset:2px; border-radius:3px}

.mono{font-family:"IBM Plex Mono", ui-monospace, SFMono-Regular, Menlo, monospace}
.eyebrow{
  font-family:"IBM Plex Mono", ui-monospace, monospace; font-size:11px;
  letter-spacing:.13em; text-transform:uppercase; color:var(--ink-3); margin:0;
}

/* ---------- shell ---------- */
.wrap{max-width:1240px; margin:0 auto; padding:0 24px 96px}
.layout{display:grid; grid-template-columns:212px minmax(0,1fr); gap:40px; align-items:start}
@media (max-width:940px){ .layout{grid-template-columns:1fr; gap:24px} }

/* ---------- masthead ---------- */
.mast{padding:56px 0 28px; border-bottom:1px solid var(--rule)}
.mast h1{
  font-family:"IBM Plex Serif", Georgia, serif; font-weight:600;
  font-size:clamp(30px,4.4vw,46px); line-height:1.08; letter-spacing:-.018em; margin:12px 0 0;
}
.mast .lede{color:var(--ink-2); font-size:17px; max-width:64ch; margin:14px 0 0}
.meta{display:flex; flex-wrap:wrap; gap:8px 10px; margin:22px 0 0; padding:0; list-style:none}
.meta li{
  font-family:"IBM Plex Mono", monospace; font-size:11.5px; color:var(--ink-2);
  background:var(--surface); border:1px solid var(--rule); border-radius:999px; padding:4px 11px;
}
.meta b{color:var(--ink); font-weight:600}

/* ---------- nav rail ---------- */
.rail{position:sticky; top:16px; max-height:calc(100vh - 32px); overflow-y:auto; padding:20px 0}
@media (max-width:940px){ .rail{position:static; max-height:none} }
.navgroup + .navgroup{margin-top:18px}
.navhead{
  font-family:"IBM Plex Mono", monospace; font-size:10.5px; letter-spacing:.14em;
  text-transform:uppercase; color:var(--ink-3); margin:0 0 8px;
}
.navlinks{display:flex; flex-direction:column; gap:1px}
@media (max-width:940px){ .navlinks{flex-direction:row; flex-wrap:wrap; gap:6px} }
.navlinks a{
  font-size:13px; color:var(--ink-2); padding:3px 8px; border-radius:5px;
  border-left:2px solid transparent;
}
.navlinks a:hover{background:var(--surface); color:var(--ink); text-decoration:none; border-left-color:var(--accent)}

/* ---------- generic blocks ---------- */
section.block{margin:46px 0 0}
section.block > h2{
  font-family:"IBM Plex Serif", Georgia, serif; font-weight:600;
  font-size:23px; letter-spacing:-.01em; margin:0 0 6px;
}
section.block > .sub{color:var(--ink-2); margin:0 0 20px; max-width:66ch; font-size:14.5px}

.card{background:var(--surface); border:1px solid var(--rule); border-radius:10px; box-shadow:var(--shadow)}

/* ---------- tiles ---------- */
.tiles{display:grid; grid-template-columns:repeat(auto-fit,minmax(168px,1fr)); gap:12px}
.tile{padding:16px 18px}
.tile .k{font-family:"IBM Plex Mono",monospace; font-size:10.5px; letter-spacing:.12em;
  text-transform:uppercase; color:var(--ink-3); margin:0}
.tile .v{font-size:30px; font-weight:600; letter-spacing:-.02em; margin:6px 0 0; line-height:1}
.tile .n{font-size:12.5px; color:var(--ink-2); margin:6px 0 0}

/* ---------- rollup bars ---------- */
.rollup{padding:6px 18px 16px}
.rrow{display:grid; grid-template-columns:88px 152px minmax(80px,1fr) 132px; gap:12px;
  align-items:center; padding:9px 0; border-bottom:1px solid var(--rule)}
@media (max-width:620px){ .rrow{grid-template-columns:72px 120px minmax(60px,1fr) 108px; gap:8px} }
.rrow:last-child{border-bottom:0}
.rrow .rl{font-size:12.5px; color:var(--ink-2); white-space:nowrap}
.rrow .rm{font-size:13.5px; font-weight:600; white-space:nowrap}
.bar{height:9px; background:var(--z); border-radius:5px; overflow:hidden}
.bar span{display:block; height:100%; background:var(--accent); border-radius:5px}
.rrow.stale .bar span{background:var(--ink-3)}
.rrow .rv{font-family:"IBM Plex Mono",monospace; font-size:12px; text-align:right;
  font-variant-numeric:tabular-nums; color:var(--ink-2); white-space:nowrap}
.rrow .rv b{color:var(--ink); font-weight:600}

/* ---------- notes ---------- */
.notes{display:grid; gap:10px}
.note{display:grid; grid-template-columns:auto minmax(0,1fr); gap:12px; padding:14px 16px; align-items:start}
.note .dot{width:9px; height:9px; border-radius:50%; margin-top:6px}
.note.good .dot{background:var(--good)} .note.warn .dot{background:var(--warn)}
.note.crit .dot{background:var(--crit)} .note.info .dot{background:var(--accent)}
.note h4{font-size:14.5px; margin:0 0 3px; font-weight:600}
.note p{margin:0; font-size:13.5px; color:var(--ink-2)}
.note code{font-family:"IBM Plex Mono",monospace; font-size:12.5px;
  background:var(--surface-2); border:1px solid var(--rule); border-radius:4px; padding:1px 5px}

/* ---------- scale legend ---------- */
.scale{display:flex; align-items:center; gap:10px; flex-wrap:wrap; margin:0 0 18px;
  font-family:"IBM Plex Mono",monospace; font-size:11px; color:var(--ink-3)}
.swatches{display:flex; gap:2px}
.sw{width:26px; height:14px; border-radius:2px}

/* ---------- task sections ---------- */
.task{margin:38px 0 0; scroll-margin-top:16px}
.taskhead{display:flex; align-items:baseline; gap:10px; padding:0 0 10px;
  border-bottom:2px solid var(--rule-2)}
.taskhead h3{font-family:"IBM Plex Serif",Georgia,serif; font-size:20px; font-weight:600}
.taskhead .fam{font-family:"IBM Plex Mono",monospace; font-size:10.5px; letter-spacing:.12em;
  text-transform:uppercase; color:var(--ink-3); margin:0}
.legend{margin:12px 0 0; font-size:13px}
.legend summary{cursor:pointer; color:var(--ink-2); font-size:12.5px;
  font-family:"IBM Plex Mono",monospace}
.legend ul{margin:10px 0 0; padding:0 0 0 2px; list-style:none; display:grid; gap:4px}
.legend li{font-size:13px; color:var(--ink-2)}
.cpkey{font-family:"IBM Plex Mono",monospace; font-size:11px; color:var(--accent-2);
  background:var(--surface-2); border:1px solid var(--rule); border-radius:4px;
  padding:1px 5px; margin-right:6px}

.insts{display:grid; gap:16px; margin:16px 0 0}
@media (min-width:1080px){ .insts{grid-template-columns:1fr 1fr} }
.inst{margin:0; background:var(--surface); border:1px solid var(--rule);
  border-radius:10px; box-shadow:var(--shadow); overflow:hidden}
.inst figcaption{font-family:"IBM Plex Mono",monospace; font-size:11px; letter-spacing:.1em;
  text-transform:uppercase; color:var(--ink-3); padding:11px 14px 9px;
  border-bottom:1px solid var(--rule); background:var(--surface-2)}
.scroll{overflow-x:auto}

table{border-collapse:separate; border-spacing:0; width:100%; font-size:13px}
th,td{padding:5px 7px; text-align:center; white-space:nowrap}
thead th{font-family:"IBM Plex Mono",monospace; font-size:10.5px; font-weight:500;
  color:var(--ink-3); letter-spacing:.06em; border-bottom:1px solid var(--rule)}
th.obs{width:76px; text-align:left; font-family:"IBM Plex Mono",monospace; font-size:10.5px;
  letter-spacing:.08em; text-transform:uppercase; color:var(--ink-3);
  vertical-align:middle; border-right:1px solid var(--rule); padding-left:14px}
th.mdl{width:92px; text-align:left; font-weight:500; color:var(--ink-2); font-size:12.5px}
tr.maxrow th{text-align:right; padding-right:10px; font-family:"IBM Plex Mono",monospace;
  font-size:10.5px; color:var(--ink-3); letter-spacing:.06em}
td.mx{font-family:"IBM Plex Mono",monospace; font-size:11px; color:var(--ink-3);
  font-variant-numeric:tabular-nums; border-bottom:1px solid var(--rule)}
tbody td{font-family:"IBM Plex Mono",monospace; font-variant-numeric:tabular-nums;
  font-size:12.5px; border-bottom:1px solid var(--rule)}
tbody tr:last-child td, tbody tr:last-child th{border-bottom:0}
tbody th{border-bottom:1px solid var(--rule)}
td.c, td.tot{border-radius:0}
td.tot{font-weight:600; border-left:1px solid var(--rule)}
td.na{color:var(--ink-3); background:transparent}
td.z{background:var(--z); color:var(--z-ink)}
td.s1{background:var(--s1); color:var(--s1i)} td.s2{background:var(--s2); color:var(--s2i)}
td.s3{background:var(--s3); color:var(--s3i)} td.s4{background:var(--s4); color:var(--s4i)}
td.s5{background:var(--s5); color:var(--s5i)} td.s6{background:var(--s6); color:var(--s6i)}
td.s7{background:var(--s7); color:var(--s7i)}
td.mm{box-shadow:inset 0 0 0 1.5px var(--warn)}
/* an empty or absent document reads as "nothing was produced", never as a score */
td.flag{background:repeating-linear-gradient(135deg,var(--z),var(--z) 4px,
  transparent 4px,transparent 8px); color:var(--ink-3); font-size:14px; font-weight:600}
td.tot.flag{color:var(--ink-2)}
.rowmark{color:var(--ink-3); font-weight:600; margin-left:4px; font-size:13px}
.flagkey{font-family:"IBM Plex Mono",monospace; font-size:14px; font-weight:600;
  color:var(--ink-2); border:1px solid var(--rule); border-radius:4px;
  background:var(--surface); padding:0 7px; line-height:18px; display:inline-block}
.tag{font-family:"IBM Plex Mono",monospace; font-size:9.5px; letter-spacing:.06em;
  text-transform:uppercase; border-radius:3px; padding:1px 4px; margin-left:4px;
  border:1px solid var(--rule-2); color:var(--ink-3); white-space:nowrap;
  display:inline-block; vertical-align:1px}

/* ---------- swings table ---------- */
.plain{width:100%; font-size:13px}
.plain th{text-align:left; font-family:"IBM Plex Mono",monospace; font-size:10.5px;
  letter-spacing:.08em; text-transform:uppercase; color:var(--ink-3);
  border-bottom:1px solid var(--rule); padding:8px 10px}
.plain td{text-align:left; padding:7px 10px; border-bottom:1px solid var(--rule);
  color:var(--ink-2); white-space:nowrap}
.plain td.num{font-family:"IBM Plex Mono",monospace; font-variant-numeric:tabular-nums; text-align:right}
.up{color:var(--good); font-weight:600} .down{color:var(--crit); font-weight:600}
.plain tr:last-child td{border-bottom:0}

footer{margin:56px 0 0; padding:22px 0 0; border-top:1px solid var(--rule);
  font-size:12.5px; color:var(--ink-3)}
@media (prefers-reduced-motion: reduce){ *{animation:none !important; transition:none !important} }
"""
