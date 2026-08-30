"""Re-grade every canonical KNOWS trial with the current (new) evaluators.

Resumable: completed trials are recorded in progress.jsonl and skipped on
re-run. The Playwright UI share fallback is disabled by default so parallel
workers never contend over a browser -- trials that fail the Drive-API share
are re-tried serially afterwards by --repair.
"""
import argparse, json, os, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

REPO = Path("/Users/farhanishmam/GitHub Projects/BrowserGym-Knows")
# Evaluators using get_base_path()==os.getcwd() (docs_37, slides_51) resolve their
# gold-data paths relative to CWD, so run every regrade from browsergym/knows.
EVAL_CWD = REPO / "browsergym" / "knows"
PYBIN = "/opt/miniconda3/envs/knows/bin/python"
SP = Path(__file__).resolve().parent
LOGDIR = SP / "regrade_logs"; LOGDIR.mkdir(exist_ok=True)
PROGRESS = SP / "progress.jsonl"

def done_set():
    d = {}
    if PROGRESS.exists():
        for line in PROGRESS.read_text().splitlines():
            if not line.strip(): continue
            try: r = json.loads(line)
            except Exception: continue
            d[r["exp_dir"]] = r
    return d

def run_one(entry, ui_fallback, timeout):
    exp = entry["exp_dir"]
    cmd = [PYBIN, str(REPO / "scripts" / "regrade_trial.py"), "--no-auto-prompt"]
    if not ui_fallback:
        cmd.append("--no-ui-share-fallback")
    cmd.append(str(REPO / "results" / exp))
    env = dict(os.environ)
    env["PYTHONWARNINGS"] = "ignore"
    t0 = time.time()
    try:
        p = subprocess.run(cmd, cwd=EVAL_CWD, env=env, capture_output=True,
                           text=True, timeout=timeout)
        rc, out, err = p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired as e:
        rc, out, err = 124, (e.stdout or b"").decode(errors="replace") if isinstance(e.stdout, bytes) else (e.stdout or ""), "TIMEOUT"
    dt = time.time() - t0
    safe = exp.replace("/", "__")
    (LOGDIR / f"{safe}.log").write_text((out or "") + "\n--- STDERR ---\n" + (err or ""))
    rec = {**{k: entry[k] for k in ("obs","model","split","instance","exp_dir")},
           "rc": rc, "seconds": round(dt,1),
           "status": "ok" if rc == 0 else "fail",
           "error": (err or "").strip().splitlines()[-1][:300] if rc != 0 else ""}
    return rec

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--timeout", type=int, default=1200)
    ap.add_argument("--ui-fallback", action="store_true",
                    help="allow the Playwright share fallback (use serially)")
    ap.add_argument("--repair", action="store_true",
                    help="only re-run trials previously recorded as failed")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--only", default="", help="substring filter on exp_dir")
    ap.add_argument("--force", action="store_true", help="re-run even if already ok")
    a = ap.parse_args()

    man = json.loads((SP / "manifest.json").read_text())
    prev = done_set()
    if a.repair:
        todo = [m for m in man if prev.get(m["exp_dir"], {}).get("status") == "fail"]
    elif a.force:
        todo = list(man)
    else:
        todo = [m for m in man if prev.get(m["exp_dir"], {}).get("status") != "ok"]
    if a.only:
        todo = [m for m in todo if a.only in m["exp_dir"]]
    if a.limit: todo = todo[:a.limit]
    print(f"manifest={len(man)} already_ok={sum(1 for r in prev.values() if r['status']=='ok')} todo={len(todo)} jobs={a.jobs}", flush=True)
    if not todo: return 0

    t0, n_ok, n_fail = time.time(), 0, 0
    with open(PROGRESS, "a") as fp, ThreadPoolExecutor(max_workers=a.jobs) as ex:
        futs = {ex.submit(run_one, m, a.ui_fallback, a.timeout): m for m in todo}
        for i, f in enumerate(as_completed(futs), 1):
            rec = f.result()
            fp.write(json.dumps(rec) + "\n"); fp.flush()
            n_ok += rec["status"] == "ok"; n_fail += rec["status"] == "fail"
            el = time.time() - t0
            eta = (el / i) * (len(todo) - i)
            print(f"[{i}/{len(todo)}] {rec['status']:4s} {rec['seconds']:6.1f}s "
                  f"ok={n_ok} fail={n_fail} eta={eta/60:.0f}m  {rec['exp_dir'][:90]}"
                  + (f"  :: {rec['error'][:120]}" if rec["status"] == "fail" else ""), flush=True)
    print(f"DONE ok={n_ok} fail={n_fail} elapsed={(time.time()-t0)/60:.1f}m", flush=True)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
