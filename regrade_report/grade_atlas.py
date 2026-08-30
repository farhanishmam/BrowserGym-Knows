"""Grade the Atlas agent's Google Workspace documents and emit the ``atlas`` dictionary.

Atlas has no trajectories in this repo -- only the finished documents (shared as
Drive links in ``atlas_docs.md``). This script grades each document with the
current Knows evaluators and writes a dictionary in the same shape as
``baseline_dictionary.json`` (top-level key ``atlas``), so Atlas can be compared
with the six re-graded baselines checkpoint-for-checkpoint.

Outputs (all beside this file):
    atlas_grades/<split>_instance_<n>.json   per-document grade incl. every evaluator step
    atlas_logs/<split>_instance_<n>.log      evaluator stdout/stderr
    atlas_dictionary.json / atlas_dictionary.csv

Usage:
    python regrade_report/grade_atlas.py [--jobs 4] [--force] [--only docs_5]

Every grade runs in its own subprocess with ``cwd = browsergym/knows`` -- the
docs_1 / docs_5 / docs_11 evaluators resolve gold-data paths from
``get_base_path() == os.getcwd()`` (see README.md, "The working-directory trap").
Instances are mapped from the Drive titles ``Atlas_Docs_<split>_Instance_<n>``.

Entries that ``sync_dictionaries.py`` carried over from the published scorecard
(``source: "previous_run"``) are preserved verbatim by ``_assemble`` -- a re-run
never overwrites a hand-entered score with a document-only regrade.
"""
import argparse, csv, json, os, re, subprocess, sys, time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

SP = Path(__file__).resolve().parent
REPO = SP.parent
EVAL_CWD = REPO / "browsergym" / "knows"
PYBIN = "/opt/miniconda3/envs/knows/bin/python"
GRADES = SP / "atlas_grades"
LOGS = SP / "atlas_logs"
FAM_ORDER = {"docs": 0, "sheets": 1, "slides": 2}

# split -> {instance: doc_id}. Titles verified via Drive API (docs_1/5/11 on 2026-08-29,
# docs_31/37 on 2026-08-30): every id is named Atlas_Docs_<split>_Instance_<n>.
# Docs-5 instance 5 was not provided. Sheets/Slides titles verified 2026-08-30 (Atlas_<Family>_<n>_Instance_<k>);
# Sheets-2 (all) and Slides-51 instance 3 were not provided. Slides-17 (all five) and Sheets-28 instance 4
# returned 404 to the evaluator service account on 2026-08-30 (not shared with it) -- kept so the failure is recorded.
ATLAS_DOCS = {
    "docs_1": {
        1: "1lI3-aNO0TLXxngmb-IoJuvhT-SOAZs2gkc6qsygRYRQ",
        2: "1fdHjtLhU39msazN87LvNsFnYYrJrYWyeSyRNuL8Y4jg",
        3: "1qhOIVjH1MuBz0BsvPyNspyQNZALLkSFQQIit2xngXus",
        4: "10ZIATSmyXd6WtbVOBuHxpfUvxrmZp17n0JxzApU7EcM",
        5: "1ds97nXwW0WlD56jLDD0s7o_v-E8J6EonFg9za0o7iuc",
    },
    "docs_5": {
        1: "1pQVZMEk6KOXS-gflV8EHy75rU2gDiok-v6SJdpkVb3E",
        2: "17HRQo6XCJ4B5FiB_Vq3-BkXH7xsRElDLlc-Dwg1A8vU",
        3: "1P1Pso5_KfrtxQk9t-rY-_D_LsPhvp36Ay3sqab5gr8U",
        4: "1aRiA0eas54VYNsDDSlxL8gdRuqs357xlfWd6AnlUdL8",
    },
    "docs_11": {
        1: "1O8WWP0ybUvDkIGNItNy5F3lXJq7LWPzMwBb-P4yIMHM",
        2: "1XyGwiWMHYuh63EV-4LaiBkeW_u_YYvO8uLB8F9YgehE",
        3: "1vWJ-zVFEADymnFjVODkI903qrYmk3ALcoW7vrB2-tUQ",
        4: "1JF5LoIZd6puTUAB3QMieiiecB6WFUm-U547iV4-kIE4",
        5: "1w0yPdzJhUysA2kQwBk_7fYCDES1C0gB1VBzC00fId_U",
    },
    "docs_31": {
        1: "1tAzZjSMoAeQS_wQ2zrUrQ79l6Ehx7fcpGD4RuHcUwtA",
        2: "1WB6s_pUGbN7cqD-2-mQNQgd4vMZKJjd9oBA3VjcCJFY",
        3: "1UWR7DfMfO1KMrjAwAmWSAtw_e77E-8hXE5k0yw0Uy48",
        4: "1_PibRs1UDsd-V8N0wrGTO9pcdZmrkplmXzRQqQIOcG8",
        5: "1Ym9IG7QyZ2-GwA7fJAQZN_uQi_mebOXCpIDjkhUl3sY",
    },
    "docs_37": {
        1: "1RUFjWBveSTgsMIgqRYoc0RD97WHOlTIFlPhLMzkvKY4",
        2: "1FfBC1pz1GFBa0-RllZHAP8DOz7E1cplLZ_8ddhZqdZw",
        3: "1Prf31AEa75tQ_wDkAjPwRDPFNS_VrFkHBPhsSySEfSY",
        4: "1_MHhQbfRZk2Rrkmy_trqLDWiP0MblmqL3Ywp4mOKP0Y",
        5: "1ecIjknxIAVMwzsEaAGDpr8RQj3MmzjN2ZD9GNUReb3c",
    },
    "sheets_6": {
        1: "1NF6XlxXNpVaAR7j0KcEv6sxz9EOXE5aK0v3vpnxmawg",
        2: "1gyu84TqyoDCBdOHS3iu0IAPMzq3xrVl4TtYyroyICsw",
        3: "1K6Fza58Nanrr6dfGOZaRcjhWa2eoO0DW-rtfU92foGw",
        4: "1atqG2fgCCfjLPnQuuToifxNTpZzWc4SeYdNsnDR4BZg",
        5: "194eLI8WIANb-x-1NETjkInNzYEKkh87y6lUdrZkmuqU",
    },
    "sheets_7": {
        1: "1jgS5ykucL3pKphni-J8t87ZzaA5Gz1YXzGaHQa8HlVc",
        2: "138Bexhn4w-f_1nlwM6gG_EKj9uWkQhYWwAStLswwwro",
        3: "1vN08C_sDTG_kSg1wDtmzDpdXqftUBVEOrgE-Xkc7YdI",
        4: "18pN53v1a__A9ENd-_ZRkQgEFh7F9hWTy_U6EBasLjPw",
        5: "1LI-w4GItPPJT4oi4687k5IG4WqHMWoS655D9eDDjqgs",
    },
    "sheets_10": {
        1: "1Z7mvWSHxbJvlu4MfCUuijZbytBZcNFlw20X0_qPmVEM",
        2: "1bUih3NtqdLzrOrg-YAcygYdlg05Dmig4Ik1-i1tihSA",
        3: "1vX2IGtB3pvZ1zlk7njkU9O_n0wWcnEKfUe_q4t7x0R8",
        4: "15vJPZOU81y_H3tOu1k8Ar7KB1UDcD5LxOCIlawooL40",
        5: "1WeyU5MkoR8dTqXWoUIaGGFmjU6ufIeNsaIE8C86cBpI",
    },
    "sheets_25": {
        1: "1uM4mTxg-YSfg8uICZfAM2Cd4rK5KX8-kejJ-5VPLwl8",
        2: "1VCO4hsTpDiAFm8idBC_w7-LHRhb-EpR7IZdhk1aJiGc",
        3: "19uvnp2ZkT3ovQERiLxb9RV8RMv63NX0aYgeYcCBbKvQ",
        4: "1gnV4YZnTgO6EyIHau64JWKOrLKTQ6Za-ifSjjmKUfao",
        5: "1za_yoTOwk5eulZ_e3mUOniMOb5IAHg2kHCqgsvEQFd8",
    },
    "sheets_28": {
        1: "1DH_u_I0KK9LWvoY0cyXVO-Nj7TGPbd4-W8fYA0Vx9bk",
        2: "15BgoJxPPwyXIn8DgDOc-lQuQ4XcL8pkRsSC_P7OeIbk",
        3: "1aVK7j4FkZAiuW1xTRdRlxivwQO4GBcEgtbrCrQIEr-0",
        4: "1qify9NAPpLe8hqinOBedArqu7WzsAZOdzS6rsLaxHCQ",
        5: "1Fvj0X6cdMKnMabPFOICHp_4O9KieGqmuPAoxmcB60us",
    },
    "sheets_38": {
        1: "1tkm20Z5qcVGgXsy5qKUbZGUj1pmtsLB20ewspsrnE-M",
        2: "1zZ216Vyxo0oyhMj8bSuR29pw_sj3ZZV86LW_0v8SCcQ",
        3: "1XwyXeVNpCarmT1nVODsAjkyJoEWFpcrWy2RnHcEUJlg",
        4: "1zrqTGm0ki_73YNSvHc8xYrrZCB9kfyTI22-8V2Leqi0",
        5: "13WXxgeNM2lbL3RTJslfrMK43UnQvvUPCXBQ-fsNlyMA",
    },
    "sheets_45": {
        1: "1m0XF5OKIa0JaL9Y1Tjhi3eysdrKIu13Q31QG_ftSWuM",
        2: "1yAu3eGepCzbBNRNlPQhivIvfEkrPXutOBt66XveErQQ",
        3: "1tnj2tlWfQgWDMR6hFBz9UYfknKMEG3Ds-GxTyMFIJN8",
        4: "1xOYI6tPGd9y3-bZO2Ll01ZAs5kHQRn97WtFy68CWLyU",
        5: "1NqGsErEp-1urpclW0UQ-0XzaBwpcMALUQFJXSkWgjdk",
    },
    "sheets_55": {
        1: "1iBlvpvOsvyo9Dh3RSHsRC9WvmFlrVYQEP1a52-OEgIs",
        2: "1Mi0BU5LMUj84CrzJJgeZg-0HedCzv1TMKi0sNCSCtLg",
        3: "111oM4j2mQzLW7P4hw6prv-Z7pmclCpqwPOfB5fvAyjw",
        4: "16pu3Ku1gXuEvOQK4_Z1ThOfp8jzQp_twqp4hEp8Yxr8",
        5: "10FFr84axBSv0NQWAckbDDzTL7dzUOe0vlLGzH4Y1llc",
    },
    "slides_17": {
        1: "16yI2SG4TDHwI-vHoPM1EmkZcwU2xj6QqsDuvBl0d_G0",
        2: "1W5Bi_tlfkbET20l1YSfRJlqlmEk8aEAuxn7xbnVlqo8",
        3: "11Ab35-QxNhGxLC444ZJbzupkS2ww_SXbAXYCvpWP88o",
        4: "11K_pYT11XptH3gIcrHdnQQRX_uYf8VAu6ua7I7HHXZE",
        5: "16iLbyUf3NP6heK_eNDuzyNyrNlESq_xKokfHVDux62o",
    },
    "slides_20": {
        1: "18hmDHYvCPpYxRf3BHxwK7gz40D3Os16Ugj4ROu-QiTc",
        2: "1n_NhYOVrSx1m_pZG2oVFAUbNbayGzWf9Zp4dKH6hNKo",
        3: "1DCMW7mzW1RAcMFGg-VLljkiFIWZ59JKQB622e3OuWIY",
        4: "1Q1261tj7OBltfwHn7vZ22ak9Qg-vBUp5N-jmXdfVngQ",
        5: "1eURiFp8HruO2RHnlOCuq_9W0KJuOayp9g9aEhNiVD84",
    },
    "slides_26": {
        1: "18RA278YqyJP9LqzidD4OsYmgqUFPqRVzq_qjg17asIA",
        2: "1uV654d8ssXQQL_ELV6RhdQVyeMevaOqDivEEsqg6DEU",
        3: "1Qmp7kCpzFAFppUVlS79nwuKqitAsAbpLZhtx3c5NuH0",
        4: "11OZaFX3al2DswQsKXeF3c-0yVgiQMktkv8qyiKjns04",
        5: "1enjh70gDyZwjC715Y_WFoIYsylKGWkXkdmlZMl9ztAI",
    },
    "slides_29": {
        1: "1WQIRtauwWNyBzb_JDiB5_hUhm4jrGwS3YXzr2cx2hsw",
        2: "1Xi_QjO5CybuJpDVQAgADf6P9MNGgx1N_lHjsQ_w1fgg",
        3: "1-arZ8f2Uy2gpUlzutNbWVCpo7bKMZR6QiDUfjr3h8RA",
        4: "1wYKQ0p093o7s4jg76krJccNxjTdMs9kXwA43lLIhl2A",
        5: "1qtKN0p8g2sqq_L2Lp6tR4CdcH8VNqVaS3ddS_yyjYAE",
    },
    "slides_30": {
        1: "1FMG2_AVTYWmakM2PV1l_Krbifjr2wEbWJfon7tKVEiE",
        2: "1PdcVV2JiLOU5Jt3JuSGAzlqRjpXYb-Sj3OU24o0zEEE",
        3: "1wNzCo3ksep649qOvQHQGw9qluGQgL7IbRRQkGXf9AMw",
        4: "1R5bysey-uC-IkSMEJsiqfzbayUCZWg1Xf5hxYZvsNbU",
        5: "1ohoOQDKdfhQ7BxpeGWic0fVBx_35OaTvz_oJ2vwxGgs",
    },
    "slides_39": {
        1: "1HCGX_r1wZm8MBdt7VPzQnY7svTTXnjpi3bNFZ-RW85k",
        2: "1Z_8TcekQ-pvAN_kJl3IbOYjhFBneyqgKQOiH1Fy7BXU",
        3: "1Cdi7E6q8mlHPkZn0LRW00y0veX2fgHAZki_dElHFeEc",
        4: "14DlOf5nQIfOUaPAh5bD4XiHwCjHwGcvh3xtmkBTctI8",
        5: "1XqNFAy_hupxuRFoMHNKa3yJV7PLJLCB0iFtMnLwoh94",
    },
    "slides_42": {
        1: "14ogXCOfTdPXeXMQV9Cx5DDq3ktXY1iYk6cNJmacK18w",
        2: "1b3t-FdS7kADfAEytGp1skymrCdWIpjpkpjFtLRyV_8I",
        3: "10Ig1UGVLAbiw0dbiJjmUA52tKVD8_pERe8Xm_2ZIJik",
        4: "1iUcpo8Qn7Lp_ucAD7xS1HPMLD6Jsn_YI9U16HqrV7Hs",
        5: "1aap0yQMFkvHpvvkpaqbCL7FbzwXPQ0HpR9r6ikBkurI",
    },
    "slides_51": {
        1: "1KMvGXDug0Ies7RQTG9c9gfvnxLVOhfxZfN9lA5HTQ9U",
        2: "1eDyQ96D9ayp17mpYhgxuYwBqr7E2KCFlBv_6v6F_Wb0",
        4: "1iLeFgM7yk15ofRepRwt8VluTcmaYkvinXK7TnfHJMbM",
        5: "1Yu9YiStylSKjQ-hXhm32eRWONv0vc-BCEaBPi8LYRaA",
    },
}
URL_SEGMENT = {"docs": "document", "sheets": "spreadsheets", "slides": "presentation"}

# Checkpoints graded from the agent's browsing_history alone (no document evidence).
# Atlas has no trajectory, so these points are structurally unreachable for it and are
# flagged rather than removed -- the scores stay exactly what the evaluator returned.
BROWSING_HISTORY_CPS = {
    "docs_5": {1}, "docs_11": {4},
    "sheets_2": {8},    # "Website Visit Validation" (6-11 pt): recipe + per-ingredient USDA
                        # URL-visited checks. Not in ATLAS_DOCS (Atlas never provided
                        # sheets_2), first exercised by grade_comet.py.
    "sheets_6": {3},    # "Website Visit Validation" (2 pt)
    "sheets_7": {5},    # "Website Visit Validation" (2-4 pt); instance 4 has it as CP6, see below
    "sheets_25": {4},   # "Website Visit Validation" (4 pt): every step is a URL-visited check
    "sheets_38": {3},   # "Website Visit Validation" (2 pt)
    "slides_30": {4},   # "Browsing History" (2 + num_clients pt)
}
# Per-instance override of BROWSING_HISTORY_CPS: (split, instance) -> {cp_index}.
BROWSING_HISTORY_CPS_BY_INSTANCE = {("sheets_7", 4): {6}}
# Checkpoints where only SOME steps read browsing_history: split -> {cp_index: {markers}}.
# A marker is a step_id (int) or a substring of the step name (str; used where step ids are
# per-car/per-item and not stable). The rest of the checkpoint is graded from the document,
# so the checkpoint is NOT flagged requires_browsing_history; the flagged steps' max_score is
# summed into browsing_history_points instead.
#   docs_31   CP2 step 4 "Agent Visited Websites"            10 of 45 pt
#   sheets_10 CP2 step 8 "arXiv URLs Visited"                 N of 7N+10 pt  (N original papers)
#   sheets_10 CP4 step 8 "arXiv URLs Visited"                 M of 6M+20 pt  (M new papers)
#   sheets_45 CP1 step 4 "Article Research"                   1 of 5 pt
#   sheets_55 CP2 step 1 "IMDb Page Visited"                 10 of 50-80 pt
#   slides_20 CP4 step 2 "Links in Browsing History"          1 of 2 pt
#   slides_29 CP2 step 1 "Article Visit"                      1 of 6 pt
#   slides_29 CP3 "Car N - KBB Visit in History" + "Car N - Review URL in History"  10 of 55 pt
#   slides_39 CP1 step 4 "Browsing History Check"             2 of 12 pt
#   slides_39 CP3 step 1 "Browsing History for Color Images" 10 of 70 pt
# (docs_37, sheets_10, sheets_25, sheets_28, slides_17, slides_26, slides_42, slides_51 accept
# browsing_history but never read it; slides_20 CP2 receives it but ignores it.)
BROWSING_HISTORY_STEPS = {
    "docs_31": {2: {4}},
    "sheets_10": {2: {8}, 4: {8}},
    "sheets_45": {1: {4}},
    "sheets_55": {2: {1}},
    "slides_20": {4: {2}},
    "slides_29": {2: {1}, 3: {"KBB Visit in History", "Review URL in History"}},
    "slides_39": {1: {4}, 3: {1}},
}
NOTES = [
    "Graded from the finished documents only (Atlas has no trajectories); browsing_history "
    "was passed as []. Docs-1/5/11 graded 2026-08-29, Docs-31/37 and all Sheets/Slides splits "
    "graded 2026-08-30.",
    "Checkpoints flagged requires_browsing_history=true (Docs-5 CP1, Docs-11 CP4, Sheets-6 CP3, "
    "Sheets-7 CP5 [CP6 on instance 4], Sheets-25 CP4, Sheets-38 CP3, Slides-30 CP4) are graded "
    "solely from browsing_history and score 0 for Atlas by construction. Partially history-bound "
    "checkpoints (Docs-31 CP2, Sheets-10 CP2/CP4, Sheets-45 CP1, Sheets-55 CP2, Slides-20 CP4, "
    "Slides-29 CP2/CP3, Slides-39 CP1/CP3) are not flagged; their unreachable steps are listed in "
    "browsing_history_steps and their points in browsing_history_points (per checkpoint and per "
    "instance).",
    "Slides-30 was graded with the client-list Google Doc from task.md passed as client_doc_id. "
    "The regrade pipeline (batch_regrade.py / task.py) never passes it, so every other model's "
    "Slides-30 row on the scorecard is a 1-pt 'Evaluation Error' placeholder, not a score.",
    "Sheets-2 (all instances) and Slides-51 instance 3 were not provided as documents.",
    "Entries with source=previous_run (Docs-5, Docs-11) were carried over from the published "
    "scorecard by sync_dictionaries.py and are preserved as-is by grade_atlas.py; their "
    "document-only regrades remain in atlas_grades/.",
    "Docs-5 instance 5 was not provided as a document (its previous_run entry is hand-entered).",
    "Docs-5 recency checks are evaluated against the grading date, not Atlas's run date (2026-05-08).",
]


def _split_meta(split):
    family, num = split.split("_")
    return family, int(num)


def _doc_url(split, doc_id):
    family, _ = _split_meta(split)
    return f"https://docs.google.com/{URL_SEGMENT[family]}/d/{doc_id}/edit"


def _split_map():
    """run_evaluator's split -> task class map, plus any KnowsWorkspaceTask subclass it omits
    (slides_42 / SlidesProductComparisonTask on 2026-08-30), keyed by the folder prefix."""
    import run_evaluator
    from browsergym.knows import task as knows_task
    m = dict(run_evaluator._build_split_map())
    for obj in vars(knows_task).values():
        folder = getattr(obj, "TASK_FAMILY_FOLDER", "")
        if isinstance(obj, type) and folder:
            m.setdefault("_".join(folder.split("_")[:2]), obj)
    return m


def _enable_api_retries(num_retries=6):
    """Make every googleapiclient ``execute()`` retry 429/5xx with backoff.

    The evaluators call ``.execute()`` bare; the Sheets API allows 60 reads/min/user, so
    parallel grading tripped 429s that the evaluators swallowed as "No data found in
    spreadsheet" (a silent 0). googleapiclient's own retry loop handles 429 and 5xx.
    """
    from googleapiclient.http import HttpRequest
    orig = HttpRequest.execute

    def execute(self, http=None, num_retries=0):
        return orig(self, http=http, num_retries=max(num_retries, _enable_api_retries.n))
    _enable_api_retries.n = num_retries
    HttpRequest.execute = execute


API_ERROR_RE = re.compile(r"HttpError 429\b")


def _client_doc_id_from_task_md(task_cls, instance):
    """The Google Doc an evaluator needs besides the workspace doc (slides_30: client list)."""
    from browsergym.knows.task import EVAL_TASKS_DIR
    p = EVAL_TASKS_DIR / task_cls.TASK_FAMILY_FOLDER / f"instance_{instance}" / "task.md"
    if not p.is_file():
        return None
    m = re.search(r"docs\.google\.com/document/d/([A-Za-z0-9_-]+)", p.read_text())
    return m.group(1) if m else None


# --------------------------------------------------------------------------- #
# child mode: grade one document and dump JSON                                 #
# --------------------------------------------------------------------------- #
def grade_one(split, instance, doc_id, out_path):
    sys.path.insert(0, str(REPO / "scripts"))
    import run_evaluator  # sets sys.path / PYTHONPATH / .env exactly like the CLI
    _enable_api_retries()

    task_cls = _split_map()[split]
    task = task_cls(instance_id=instance)
    evaluator = task._load_evaluator()
    grade_fn = evaluator.grade_checkpoints
    accepted = task._accepted_kwargs(grade_fn)
    kw = {}
    if "workspace_doc_id" in accepted:
        kw["workspace_doc_id"] = doc_id
    if "browsing_history" in accepted:
        kw["browsing_history"] = []
    if "browsing_history_list" in accepted:
        kw["browsing_history_list"] = []
    if "cached_models" in accepted:
        kw["cached_models"] = None
    client_doc_id = None
    if "client_doc_id" in accepted:
        # slides_30's evaluator raises "client_doc_id is required" without the client-list
        # Google Doc linked from task.md; task.py / batch_regrade.py never pass it, which is
        # why every model shows a 1-pt "Evaluation Error" placeholder for Slides-30.
        client_doc_id = _client_doc_id_from_task_md(task_cls, instance)
        if client_doc_id:
            kw["client_doc_id"] = client_doc_id

    t0 = time.time()
    result = grade_fn(**kw)
    info = {}
    reward, breakdown = task_cls._summarize_result(result, info)
    if run_evaluator._result_has_fetch_permission_error(result):
        raise RuntimeError("service account could not fetch the document (permission error)")

    rec = {
        "split": split, "instance": instance, "doc_id": doc_id,
        "client_doc_id": client_doc_id,
        "task_family": task_cls.TASK_FAMILY_FOLDER,
        "workspace_kind": task_cls.WORKSPACE_KIND,
        "status": "ok", "seconds": round(time.time() - t0, 1),
        "reward": reward,
        "score_result": breakdown["eval.score_result"],
        "score_total": breakdown["eval.score_total"],
        "score_fraction": breakdown["eval.score_fraction"],
        "checkpoints": info["checkpoints"],
        "evaluation": info.get("evaluation"),
    }
    Path(out_path).write_text(json.dumps(rec, indent=2, default=str))
    print(f"FINAL SCORE: {rec['score_result']} / {rec['score_total']}")


# --------------------------------------------------------------------------- #
# parent mode: fan out, then assemble the dictionary                           #
# --------------------------------------------------------------------------- #
def _run_child(split, instance, doc_id, timeout):
    stem = f"{split}_instance_{instance}"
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
    if API_ERROR_RE.search(text):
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


def _carried_over():
    """Entries sync_dictionaries.py wrote from the scorecard page (source=previous_run).

    Keyed by (task, instance). Identity fields the sync omits (task_num, split, doc_id)
    are filled in so downstream readers (aggregate_scores.load_atlas) don't KeyError.
    """
    f = SP / "atlas_dictionary.json"
    if not f.is_file():
        return {}
    try:
        tasks = json.loads(f.read_text())["atlas"]["tasks"]
    except Exception:
        return {}
    out = {}
    for task, insts in tasks.items():
        for _, e in insts.items():
            if e.get("source") != "previous_run":
                continue
            family, num = e["task"].split("-")[0].lower(), int(e["task"].split("-")[1])
            split = f"{family}_{num}"
            e = OrderedDict(e)
            e.setdefault("family", family)
            e.setdefault("task_num", num)
            if not e.get("split"):
                e["split"] = f"{num}_{family}"
            doc_id = ATLAS_DOCS.get(split, {}).get(e["instance"])
            e.setdefault("doc_id", doc_id)
            e.setdefault("doc_url", _doc_url(split, doc_id) if doc_id else None)
            out[(e["task"], e["instance"])] = e
    return out


# Where a flagged step's recorded max_score is not its real weight (sheets_10 adds the visited
# count straight into checkpoint.result with add_step's default max_score=1): cp_total -> points.
BROWSING_HISTORY_POINTS = {
    "sheets_10": {2: lambda total: (total - 10) // 7, 4: lambda total: (total - 20) // 6},
}


def _step_is_bh(step, markers):
    sid, name = step.get("step_id"), step.get("name") or ""
    return any((m == sid) if isinstance(m, int) else (m in name) for m in markers)


def _cp_entry(split, instance, c):
    idx = c["index"]
    whole_cps = BROWSING_HISTORY_CPS_BY_INSTANCE.get((split, instance),
                                                     BROWSING_HISTORY_CPS.get(split, set()))
    whole = idx in whole_cps
    markers = BROWSING_HISTORY_STEPS.get(split, {}).get(idx, set())
    steps = c.get("steps") or []
    bh_steps = [s for s in steps if _step_is_bh(s, markers)]
    points_fn = BROWSING_HISTORY_POINTS.get(split, {}).get(idx)
    if whole:
        bh_points = c["total"]
    elif points_fn and bh_steps:
        bh_points = points_fn(c["total"])
    else:
        bh_points = sum(s.get("max_score") or 0 for s in bh_steps)
    return {"cp": f"CP{idx}", "index": idx, "name": c["name"],
            "result": c["result"], "max_points": c["total"],
            "fraction": (c["result"] / c["total"]) if c["total"] else None,
            "requires_browsing_history": whole,
            "browsing_history_steps": [s.get("step_id") for s in bh_steps],
            "browsing_history_points": bh_points}


def _assemble():
    carried = _carried_over()
    tasks = OrderedDict()
    for split, insts in ATLAS_DOCS.items():
        family, num = _split_meta(split)
        task_name = f"{family.capitalize()}-{num}"
        for inst, doc_id in insts.items():
            if (task_name, inst) in carried:
                continue  # hand-entered on the page; the regrade must not overwrite it
            p = GRADES / f"{split}_instance_{inst}.json"
            if not p.exists():
                continue
            g = json.loads(p.read_text())
            entry = OrderedDict([
                ("task", task_name), ("family", family), ("task_num", num),
                ("split", f"{num}_{family}"), ("instance", inst),
                ("exp_dir", None),
                ("doc_id", doc_id), ("doc_url", _doc_url(split, doc_id)),
                ("regrade_status", g["status"]),
                ("source", "regraded"),
                ("score_result", g.get("score_result")),
                ("score_total", g.get("score_total")),
                ("score_fraction", g.get("score_fraction")),
                ("checkpoints", [_cp_entry(split, inst, c) for c in g.get("checkpoints") or []]),
            ])
            entry["browsing_history_points"] = sum(
                c["browsing_history_points"] for c in entry["checkpoints"])
            if g["status"] != "ok":
                entry["error"] = g.get("error")
            tasks.setdefault(task_name, OrderedDict())[f"instance_{inst}"] = entry
    for (task_name, inst), e in carried.items():
        tasks.setdefault(task_name, OrderedDict())[f"instance_{inst}"] = e

    ordered = OrderedDict()
    for task in sorted(tasks, key=lambda t: (FAM_ORDER[next(iter(tasks[t].values()))["family"]],
                                             next(iter(tasks[t].values()))["task_num"])):
        ordered[task] = OrderedDict(sorted(tasks[task].items(), key=lambda kv: kv[1]["instance"]))
    scored = [e for v in ordered.values() for e in v.values() if e["score_fraction"] is not None]
    doc = OrderedDict([("atlas", OrderedDict([
        ("label", "Atlas"), ("obs", "atlas"), ("model", "atlas"),
        ("n_trials", sum(len(v) for v in ordered.values())),
        ("n_scored", len(scored)),
        ("mean_score_fraction", sum(e["score_fraction"] for e in scored) / len(scored) if scored else None),
        ("notes", NOTES),
        ("tasks", ordered),
    ]))])
    (SP / "atlas_dictionary.json").write_text(json.dumps(doc, indent=2))

    # Same column order as sync_dictionaries.rewrite_csv, plus the Atlas-only columns at the end.
    with open(SP / "atlas_dictionary.csv", "w", newline="") as fp:
        w = csv.writer(fp)
        w.writerow(["baseline", "baseline_label", "obs", "model", "task", "family", "split",
                    "instance", "cp", "checkpoint_name", "cp_result", "cp_max_points",
                    "cp_fraction", "trial_result", "trial_total", "trial_fraction",
                    "regrade_status", "source", "exp_dir",
                    "cp_requires_browsing_history", "cp_browsing_history_points", "doc_id"])
        b = doc["atlas"]
        for task, insts in b["tasks"].items():
            for _, e in insts.items():
                base = ["atlas", b["label"], b["obs"], b["model"], task, e.get("family"),
                        e.get("split"), e["instance"]]
                tail = [e["score_result"], e["score_total"], e["score_fraction"],
                        e.get("regrade_status"), e.get("source", "regraded"), e.get("exp_dir")]
                if not e.get("checkpoints"):
                    w.writerow(base + ["", "", "", "", ""] + tail + ["", "", e.get("doc_id")])
                for c in e["checkpoints"]:
                    w.writerow(base + [c["cp"], c["name"], c["result"], c["max_points"], c.get("fraction")]
                               + tail + [c.get("requires_browsing_history", False),
                                         c.get("browsing_history_points", 0), e.get("doc_id")])
    return doc


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--grade-one", nargs=4, metavar=("SPLIT", "INSTANCE", "DOC_ID", "OUT"))
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--timeout", type=int, default=1200)
    ap.add_argument("--force", action="store_true", help="re-grade even if a grade file exists")
    ap.add_argument("--only", default="", help="substring filter on '<split>_instance_<n>'")
    ap.add_argument("--assemble-only", action="store_true")
    a = ap.parse_args()

    if a.grade_one:
        split, inst, doc_id, out = a.grade_one
        grade_one(split, int(inst), doc_id, out)
        return 0

    GRADES.mkdir(exist_ok=True); LOGS.mkdir(exist_ok=True)
    if not a.assemble_only:
        todo = []
        for split, insts in ATLAS_DOCS.items():
            for inst, doc_id in insts.items():
                stem = f"{split}_instance_{inst}"
                if a.only and a.only not in stem:
                    continue
                p = GRADES / f"{stem}.json"
                if p.exists() and not a.force:
                    try:
                        if json.loads(p.read_text()).get("status") == "ok":
                            continue
                    except Exception:
                        pass
                todo.append((split, inst, doc_id))
        print(f"docs={sum(len(v) for v in ATLAS_DOCS.values())} todo={len(todo)} jobs={a.jobs}", flush=True)
        t0 = time.time()
        with ThreadPoolExecutor(max_workers=a.jobs) as ex:
            futs = {ex.submit(_run_child, s, i, d, a.timeout): (s, i) for s, i, d in todo}
            for n, f in enumerate(as_completed(futs), 1):
                r = f.result()
                s, i = futs[f]
                if r["status"] == "ok":
                    print(f"[{n}/{len(todo)}] ok   {r['seconds']:6.1f}s  {s} inst{i}  "
                          f"{r['score_result']}/{r['score_total']} ({r['score_fraction']:.3f})", flush=True)
                else:
                    print(f"[{n}/{len(todo)}] FAIL {r['seconds']:6.1f}s  {s} inst{i}  :: {r.get('error','')[:160]}", flush=True)
        print(f"graded in {(time.time()-t0)/60:.1f}m", flush=True)

    doc = _assemble()
    b = doc["atlas"]
    print(f"\natlas: trials={b['n_trials']} scored={b['n_scored']} "
          f"mean={b['mean_score_fraction']:.3f}" if b["mean_score_fraction"] is not None else "\natlas: nothing scored")
    for task, insts in b["tasks"].items():
        for k, e in insts.items():
            st = e.get("regrade_status") or "?"
            print(f"  {task:<8} {k:<11} {st:<12} {e['score_result']}/{e['score_total']}"
                  + (f"  ({e['score_fraction']:.3f})" if e["score_fraction"] is not None else "")
                  + (f"  :: {e.get('error','')[:100]}" if st not in ("ok", "previous_run") else ""))
    print("wrote regrade_report/atlas_dictionary.json / .csv")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
