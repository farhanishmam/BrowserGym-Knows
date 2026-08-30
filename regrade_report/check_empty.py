"""Measure how much content each graded trial's Workspace document actually holds.

Answers a question the scores can't: did the agent produce nothing at all, or
produce something that simply failed the checkpoints? Writes doc_content.json.
"""
import json, os, sys, time, random
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

REPO = Path("/Users/farhanishmam/GitHub Projects/BrowserGym-Knows")
SP = Path(__file__).resolve().parent
SA = REPO / "browsergym" / "knows" / "auth-data" / "service-account.json"

from google.oauth2.service_account import Credentials
from googleapiclient.discovery import build

SCOPES = ["https://www.googleapis.com/auth/drive.readonly",
          "https://www.googleapis.com/auth/documents.readonly",
          "https://www.googleapis.com/auth/spreadsheets.readonly",
          "https://www.googleapis.com/auth/presentations.readonly"]

def svc(kind):
    c = Credentials.from_service_account_file(str(SA), scopes=SCOPES)
    return {"docs": lambda: build("docs", "v1", credentials=c, cache_discovery=False),
            "sheets": lambda: build("sheets", "v4", credentials=c, cache_discovery=False),
            "slides": lambda: build("slides", "v1", credentials=c, cache_discovery=False)}[kind]()

def _text_from_elements(elems):
    n = 0; imgs = 0
    for e in elems:
        p = e.get("paragraph")
        if p:
            for pe in p.get("elements", []):
                tr = pe.get("textRun")
                if tr: n += len(tr.get("content", "").strip())
                if pe.get("inlineObjectElement"): imgs += 1
        t = e.get("table")
        if t:
            for row in t.get("tableRows", []):
                for cell in row.get("tableCells", []):
                    sub = _text_from_elements(cell.get("content", []))
                    n += sub[0]; imgs += sub[1]
    return n, imgs

def measure(kind, doc_id, tries=6):
    """Retry on Google's 429/5xx with exponential backoff + jitter."""
    for a in range(tries):
        try:
            return _measure(kind, doc_id)
        except Exception as e:
            code = getattr(getattr(e, "resp", None), "status", None)
            if code not in (429, 500, 502, 503) or a == tries - 1:
                raise
            time.sleep(min(60, 2 ** a) + random.uniform(0, 1.5))

def _measure(kind, doc_id):
    if kind == "docs":
        d = svc("docs").documents().get(documentId=doc_id).execute()
        chars, imgs = _text_from_elements(d.get("body", {}).get("content", []))
        imgs += len(d.get("inlineObjects", {}) or {})
        return {"chars": chars, "images": imgs, "units": chars + imgs * 50}
    if kind == "sheets":
        s = svc("sheets").spreadsheets().get(spreadsheetId=doc_id,
                                             includeGridData=True).execute()
        cells = 0; chars = 0; imgs = 0
        for sh in s.get("sheets", []):
            imgs += len(sh.get("charts", []) or [])
            for gd in sh.get("data", []):
                for row in gd.get("rowData", []) or []:
                    for c in row.get("values", []) or []:
                        v = c.get("formattedValue")
                        if v is not None and str(v).strip():
                            cells += 1; chars += len(str(v).strip())
        return {"cells": cells, "chars": chars, "images": imgs,
                "units": cells + imgs * 10}
    p = svc("slides").presentations().get(presentationId=doc_id).execute()
    slides = p.get("slides", []); chars = 0; imgs = 0
    for sl in slides:
        for el in sl.get("pageElements", []):
            if "image" in el or "video" in el: imgs += 1
            sh = el.get("shape") or {}
            for te in (sh.get("text", {}) or {}).get("textElements", []):
                tr = te.get("textRun")
                if tr: chars += len(tr.get("content", "").strip())
            tb = el.get("table")
            if tb:
                for row in tb.get("tableRows", []):
                    for cell in row.get("tableCells", []):
                        for te in (cell.get("text", {}) or {}).get("textElements", []):
                            tr = te.get("textRun")
                            if tr: chars += len(tr.get("content", "").strip())
    return {"slides": len(slides), "chars": chars, "images": imgs,
            "units": chars + imgs * 50}

def main():
    man = json.loads((SP / "manifest.json").read_text())
    prog = {}
    for l in (SP / "progress.jsonl").read_text().splitlines():
        if l.strip():
            r = json.loads(l); prog[r["exp_dir"]] = r
    todo = []
    for m in man:
        if prog.get(m["exp_dir"], {}).get("status") != "ok": continue
        ti = json.loads((REPO / "results" / m["exp_dir"] / "task_info.json").read_text())
        did = ti.get("doc_id") or ti.get("created_doc_id")
        kind = ti.get("workspace_kind")
        if not did or not kind: continue
        todo.append({**m, "doc_id": did, "kind": kind,
                     "score": ti.get("eval.score_result"), "max": ti.get("eval.score_total")})
    print(f"measuring {len(todo)} documents", flush=True)

    out = {}
    prior = SP / "doc_content.json"
    if prior.exists():
        out = {k: v for k, v in json.loads(prior.read_text()).items() if v.get("ok")}
        todo = [t for t in todo if t["exp_dir"] not in out]
        print(f"resuming: {len(out)} already measured, {len(todo)} to retry", flush=True)
    def work(t):
        try:
            return t["exp_dir"], {**t, **measure(t["kind"], t["doc_id"]), "ok": True}
        except Exception as e:
            return t["exp_dir"], {**t, "ok": False, "error": str(e)[:200]}
    with ThreadPoolExecutor(max_workers=4) as ex:
        futs = [ex.submit(work, t) for t in todo]
        for i, f in enumerate(as_completed(futs), 1):
            k, v = f.result(); out[k] = v
            if i % 60 == 0: print(f"  {i}/{len(todo)}", flush=True)
    (SP / "doc_content.json").write_text(json.dumps(out, indent=2))
    bad = [v for v in out.values() if not v["ok"]]
    print(f"done. measured={len(out)-len(bad)} failed={len(bad)}")
    for b in bad[:5]: print("   ", b["exp_dir"][-60:], b["error"][:90])

if __name__ == "__main__":
    main()
