#!/usr/bin/env python3
r"""
seed_db.py - Build the Unified Django 4D Timeline, Viewer & Primavera P6 Tracker database
(`django_4d_tracker/db/tracker.sqlite3` + `tracker.sqlite3.gz`) from:
  1. `D:\HAC\Programmes\34.timeline\xer\Baseline R3 Structural Activities.xlsx`
     (Sheets: `R3` for schedule hierarchy and `Elements` for WBS-matched BIM elements).
  2. `D:\HAC\Programmes\34.timeline\xer\PAFBN0327 Baseline R3.xer`
     (Enriches all 1,764 structural activities with Primavera P6 General, Status,
      4,387 Predecessor/Successor Relationships, 3,326 Resource Assignments, Calendars, and OBS).

Does NOT touch any files outside `django_4d_tracker/`.
"""
import os
import re
import gzip
import shutil
import sqlite3
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
DJANGO_ROOT = os.path.abspath(os.path.join(HERE, ".."))
PROJECT_ROOT = os.path.abspath(os.path.join(DJANGO_ROOT, ".."))
BASELINE_XLSX = os.path.join(PROJECT_ROOT, "xer", "Baseline R3 Structural Activities.xlsx")
XER_PATH = os.path.join(PROJECT_ROOT, "xer", "PAFBN0327 Baseline R3.xer")
DB_PATH = os.path.join(DJANGO_ROOT, "db", "tracker.sqlite3")

CANONICAL_FLOOR_ORDER = [
    "FL", "B5", "B4", "B3", "B2", "B1", "GF",
    "1F", "2F", "3F", "4F", "5F", "6F", "7F", "8F", "9F", "10F",
    "RF", "URF"
]

def get_floor_sort_index(floor_name):
    f = str(floor_name or "").strip().upper()
    if f in CANONICAL_FLOOR_ORDER:
        return CANONICAL_FLOOR_ORDER.index(f) * 10
    if any(k in f for k in ["FL", "FOUND", "RAFT", "FOOT", "PC", "RC"]):
        return -100
    if f.startswith("B") and f[1:].isdigit():
        return -int(f[1:]) * 10
    if f in ["GF", "GR", "0F", "GROUND", "L0"]:
        return 0
    m = re.match(r"^(\d+)\s*F?$", f)
    if m:
        return int(m.group(1)) * 10
    if "URF" in f or "UPPER ROOF" in f:
        return 1010
    if "RF" in f or "ROOF" in f:
        return 1000
    return 500

STAGE_RULES = [
    (r"vapour retarder", "VR", "Vapour Retarder", "#06b6d4"),
    (r"scaffolding", "SCAF", "Scaffolding", "#8b5cf6"),
    (r"formwork", "FW", "Formwork", "#f59e0b"),
    (r"reinforcement", "REINF", "Reinforcement", "#2563eb"),
    (r"embedded item", "EMBED", "Embedded Item", "#ec4899"),
    (r"insulation", "INSUL", "Insulation", "#14b8a6"),
    (r"pouring", "POUR", "Concrete Pouring", "#ef4444"),
    (r"curing", "Curing", "Curing", "#10b981"),
    (r"de-?shutter", "DS", "De-Shuttering", "#64748b"),
]
STAGE_RULES[7] = (r"curing", "CURE", "Curing", "#10b981")

def classify_stage(name):
    n = str(name or "").lower()
    for pat, code, label, color in STAGE_RULES:
        if re.search(pat, n):
            return code, label, color
    return "OTHER", "General Stage", "#94a3b8"

def fmt_date(val):
    if pd.isna(val) or val is None:
        return None
    if hasattr(val, "strftime"):
        return val.strftime("%Y-%m-%d")
    s = str(val).strip()
    return s[:10] if s and s.lower() != "nan" else None

def safe_float(val, default=0.0):
    v = pd.to_numeric(val, errors="coerce")
    return default if pd.isna(v) else float(v)

def safe_int(val, default=0):
    v = pd.to_numeric(val, errors="coerce")
    return default if pd.isna(v) else int(v)

TASK_TYPE_LABELS = {
    "TT_Task": "Task Dependent",
    "TT_Rsrc": "Resource Dependent",
    "TT_LOE": "Level of Effort",
    "TT_Mile": "Start Milestone",
    "TT_FinMile": "Finish Milestone",
    "TT_WBS": "WBS Summary",
}

DURATION_TYPE_LABELS = {
    "DT_FixedDUR2": "Fixed Duration & Units",
    "DT_FixedDrtn": "Fixed Duration & Units/Time",
    "DT_FixedQty": "Fixed Units",
    "DT_FixedRate": "Fixed Units/Time",
}

PCT_TYPE_LABELS = {
    "CP_Phys": "Physical",
    "CP_Drtn": "Duration",
    "CP_Units": "Units",
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
  key TEXT PRIMARY KEY,
  value TEXT
);

CREATE TABLE IF NOT EXISTS progress (
  element_id    INTEGER PRIMARY KEY,
  globalid      TEXT,
  activity_id   TEXT,
  actual_start  TEXT,
  actual_finish TEXT,
  pct_physical  REAL,
  remaining_d   REAL,
  qty_actual    REAL,
  updated_at    TEXT,
  updated_by    TEXT
);

DROP TABLE IF EXISTS wbs_nodes;
CREATE TABLE wbs_nodes (
  id                 INTEGER PRIMARY KEY AUTOINCREMENT,
  wbs_code           TEXT NOT NULL UNIQUE,
  wbs_level          TEXT,
  wbs_name           TEXT,
  phase              TEXT,
  trade              TEXT,
  plot               TEXT,
  block_villa        TEXT,
  block_name         TEXT,
  floor              TEXT,
  floor_order        INTEGER,
  part               TEXT,
  structural_element TEXT,
  bl_start           TEXT,
  bl_finish          TEXT,
  duration_d         REAL,
  total_float        REAL,
  is_critical        INTEGER,
  ifc_elements_count INTEGER
);
CREATE INDEX idx_wbs_floor ON wbs_nodes(floor_order, floor);
CREATE INDEX idx_wbs_block ON wbs_nodes(block_villa);

DROP TABLE IF EXISTS schedule_activities;
CREATE TABLE schedule_activities (
  id                     INTEGER PRIMARY KEY AUTOINCREMENT,
  activity_id            TEXT NOT NULL UNIQUE,
  wbs_code               TEXT,
  activity_name          TEXT,
  stage_code             TEXT,
  stage_label            TEXT,
  stage_color            TEXT,
  block_villa            TEXT,
  floor                  TEXT,
  floor_order            INTEGER,
  part                   TEXT,
  structural_element     TEXT,
  bl_start               TEXT,
  bl_finish              TEXT,
  original_duration      REAL,
  total_float            REAL,
  free_float             REAL DEFAULT 0,
  is_critical            INTEGER,
  actual_start           TEXT,
  actual_finish          TEXT,
  pct_physical           REAL DEFAULT 0,
  schedule_pct           REAL DEFAULT 0,
  remaining_d            REAL,
  activity_type          TEXT DEFAULT 'Task Dependent',
  duration_type          TEXT DEFAULT 'Fixed Duration & Units',
  complete_pct_type      TEXT DEFAULT 'Physical',
  calendar_name          TEXT DEFAULT 'Afrexim - 6 Days 01',
  day_hr_cnt             REAL DEFAULT 10.0,
  responsible_manager    TEXT DEFAULT 'T-Afrexim Bank',
  primary_resource       TEXT DEFAULT '',
  status_code            TEXT DEFAULT 'TK_NotStart',
  cstr_type              TEXT DEFAULT '< None >',
  cstr_date              TEXT,
  cstr_type2             TEXT DEFAULT '< None >',
  cstr_date2             TEXT,
  expect_end_date        TEXT,
  suspend_date           TEXT,
  resume_date            TEXT,
  budgeted_labor_units   REAL DEFAULT 0,
  actual_labor_units     REAL DEFAULT 0,
  remaining_labor_units  REAL DEFAULT 0,
  at_complete_labor_units REAL DEFAULT 0,
  updated_at             TEXT,
  updated_by             TEXT
);
CREATE INDEX idx_act_wbs ON schedule_activities(wbs_code);
CREATE INDEX idx_act_floor ON schedule_activities(floor_order, floor);
CREATE INDEX idx_act_stage ON schedule_activities(stage_code);

DROP TABLE IF EXISTS activity_relationships;
CREATE TABLE activity_relationships (
  id                 INTEGER PRIMARY KEY AUTOINCREMENT,
  pred_activity_id   TEXT NOT NULL,
  pred_activity_name TEXT,
  succ_activity_id   TEXT NOT NULL,
  succ_activity_name TEXT,
  rel_type           TEXT DEFAULT 'FS',
  lag_days           REAL DEFAULT 0,
  is_critical        INTEGER DEFAULT 0,
  is_driving         INTEGER DEFAULT 1,
  pred_start         TEXT,
  pred_finish        TEXT,
  succ_start         TEXT,
  succ_finish        TEXT
);
CREATE INDEX idx_rel_pred ON activity_relationships(pred_activity_id);
CREATE INDEX idx_rel_succ ON activity_relationships(succ_activity_id);

DROP TABLE IF EXISTS activity_resources;
CREATE TABLE activity_resources (
  id                 INTEGER PRIMARY KEY AUTOINCREMENT,
  activity_id        TEXT NOT NULL,
  rsrc_short_name    TEXT,
  rsrc_name          TEXT,
  rsrc_id_name       TEXT,
  rsrc_type          TEXT DEFAULT 'RT_Labor',
  unit_abbrev        TEXT DEFAULT '',
  price_per_unit     TEXT DEFAULT '0*',
  rate_type          TEXT DEFAULT 'Price / Unit',
  rate_source        TEXT DEFAULT 'Resource',
  is_primary         INTEGER DEFAULT 0,
  budgeted_units     REAL DEFAULT 0,
  actual_units       REAL DEFAULT 0,
  remaining_units    REAL DEFAULT 0,
  remaining_per_time TEXT DEFAULT '0/d',
  role_name          TEXT DEFAULT '',
  cost_account       TEXT DEFAULT ''
);
CREATE INDEX idx_rsrc_act ON activity_resources(activity_id);

DROP TABLE IF EXISTS elements;
CREATE TABLE elements (
  id                 INTEGER PRIMARY KEY AUTOINCREMENT,
  model              TEXT NOT NULL,
  block_villa        TEXT,
  wbs_code           TEXT,
  wbs_group          TEXT,
  wbs_l6             TEXT,
  activity_id        TEXT NOT NULL,
  activity_name      TEXT,
  stage_code         TEXT,
  stage_label        TEXT,
  stage_color        TEXT,
  bl_start           TEXT,
  bl_finish          TEXT,
  duration_d         REAL,
  total_float        REAL,
  zone_id            TEXT,
  zone_group         TEXT,
  floor_group        TEXT,
  floor_order        INTEGER,
  part               TEXT,
  structural_element TEXT,
  classification     TEXT,
  globalid           TEXT,
  ifc_class          TEXT,
  type_revit         TEXT,
  tag                TEXT,
  mark_ref           TEXT,
  ifc_storey         TEXT,
  unit               TEXT,
  qty                REAL,
  volume_m3          REAL,
  confidence         TEXT
);
CREATE INDEX idx_elements_activity ON elements(activity_id);
CREATE INDEX idx_elements_wbs ON elements(wbs_code);
CREATE INDEX idx_elements_zone ON elements(zone_id);
CREATE INDEX idx_elements_stage ON elements(stage_code);
CREATE INDEX idx_elements_floor ON elements(floor_order, floor_group);
CREATE INDEX idx_elements_guid ON elements(globalid);
"""


def parse_xer_data(target_act_codes):
    """
    Parses PAFBN0327 Baseline R3.xer to extract full P6 General, Status,
    Predecessor/Successor relationships, and Resource assignments for our activities.
    """
    if not os.path.exists(XER_PATH):
        print(f"WARNING: XER file not found at {XER_PATH}. Using Excel baseline only.")
        return {}, [], []

    print(f"Parsing Primavera P6 XER: {XER_PATH}")
    calendars = {}
    obs_map = {}
    wbs_obs = {}
    umeas = {}
    rsrcs = {}
    all_tasks_by_id = {}
    target_tasks_by_id = {}
    task_meta_by_code = {}
    raw_preds = []
    raw_taskrsrcs = []

    with open(XER_PATH, "r", encoding="latin1", errors="replace") as f:
        cur_table = None
        fields = {}
        for line in f:
            if line.startswith("%T\t"):
                cur_table = line.strip().split("\t")[1]
            elif line.startswith("%F\t") and cur_table:
                fields[cur_table] = line.strip().split("\t")[1:]
            elif line.startswith("%R\t") and cur_table in (
                "CALENDAR", "OBS", "PROJWBS", "UMEASURE", "RSRC", "TASK", "TASKPRED", "TASKRSRC"
            ):
                vals = line.rstrip("\r\n").split("\t")[1:]
                row = dict(zip(fields[cur_table], vals))

                if cur_table == "CALENDAR":
                    calendars[row.get("clndr_id")] = {
                        "name": row.get("clndr_name") or "Afrexim - 6 Days 01",
                        "day_hr": safe_float(row.get("day_hr_cnt"), 10.0) or 10.0,
                    }
                elif cur_table == "OBS":
                    obs_map[row.get("obs_id")] = row.get("obs_name") or "T-Afrexim Bank"
                elif cur_table == "PROJWBS":
                    wbs_obs[row.get("wbs_id")] = row.get("obs_id")
                elif cur_table == "UMEASURE":
                    umeas[row.get("unit_id")] = row.get("unit_abbrev") or ""
                elif cur_table == "RSRC":
                    rsrcs[row.get("rsrc_id")] = {
                        "short": (row.get("rsrc_short_name") or "").strip(),
                        "name": (row.get("rsrc_name") or "").strip(),
                        "type": (row.get("rsrc_type") or "RT_Labor").strip(),
                        "unit_id": row.get("unit_id"),
                    }
                elif cur_table == "TASK":
                    tid = row.get("task_id")
                    tcode = (row.get("task_code") or "").strip()
                    tname = (row.get("task_name") or "").strip()
                    clndr = calendars.get(row.get("clndr_id"), {"name": "Afrexim - 6 Days 01", "day_hr": 10.0})
                    day_hr = clndr["day_hr"]
                    tf_d = round(safe_float(row.get("total_float_hr_cnt"), 0.0) / day_hr, 1)
                    ff_d = round(safe_float(row.get("free_float_hr_cnt"), 0.0) / day_hr, 1)
                    s_dt = (row.get("target_start_date") or row.get("early_start_date") or "")[:10]
                    f_dt = (row.get("target_end_date") or row.get("early_end_date") or "")[:10]

                    t_summary = {
                        "task_id": tid,
                        "code": tcode,
                        "name": tname,
                        "start": s_dt,
                        "finish": f_dt,
                        "day_hr": day_hr,
                        "is_crit": 1 if (tf_d <= 0 or row.get("driving_path_flag") == "Y") else 0,
                        "driving": 1 if row.get("driving_path_flag") == "Y" else 0,
                    }
                    all_tasks_by_id[tid] = t_summary

                    if tcode in target_act_codes:
                        target_tasks_by_id[tid] = tcode
                        obs_id = wbs_obs.get(row.get("wbs_id"))
                        resp_mgr = obs_map.get(obs_id, "T-Afrexim Bank")
                        prim_rsrc = rsrcs.get(row.get("rsrc_id"), {}).get("name") or ""
                        b_lbr = safe_float(row.get("target_work_qty"), 0.0)
                        a_lbr = safe_float(row.get("act_work_qty"), 0.0)
                        r_lbr = safe_float(row.get("remain_work_qty"), b_lbr)

                        task_meta_by_code[tcode] = {
                            "activity_type": TASK_TYPE_LABELS.get(row.get("task_type"), "Task Dependent"),
                            "duration_type": DURATION_TYPE_LABELS.get(row.get("duration_type"), "Fixed Duration & Units"),
                            "complete_pct_type": PCT_TYPE_LABELS.get(row.get("complete_pct_type"), "Physical"),
                            "calendar_name": clndr["name"],
                            "day_hr_cnt": day_hr,
                            "responsible_manager": resp_mgr,
                            "primary_resource": prim_rsrc,
                            "status_code": row.get("status_code") or "TK_NotStart",
                            "total_float": tf_d,
                            "free_float": ff_d,
                            "is_critical": t_summary["is_crit"],
                            "cstr_type": row.get("cstr_type") or "< None >",
                            "cstr_date": (row.get("cstr_date") or "")[:10] or None,
                            "cstr_type2": row.get("cstr_type2") or "< None >",
                            "cstr_date2": (row.get("cstr_date2") or "")[:10] or None,
                            "expect_end_date": (row.get("expect_end_date") or "")[:10] or None,
                            "suspend_date": (row.get("suspend_date") or "")[:10] or None,
                            "resume_date": (row.get("resume_date") or "")[:10] or None,
                            "budgeted_labor_units": round(b_lbr, 2),
                            "actual_labor_units": round(a_lbr, 2),
                            "remaining_labor_units": round(r_lbr, 2),
                            "at_complete_labor_units": round(a_lbr + r_lbr, 2),
                        }
                elif cur_table == "TASKPRED":
                    raw_preds.append(row)
                elif cur_table == "TASKRSRC":
                    raw_taskrsrcs.append(row)

    # Build Relationship rows where either predecessor or successor is in our 1,764 activities
    rel_rows = []
    for pr in raw_preds:
        succ_tid = pr.get("task_id")
        pred_tid = pr.get("pred_task_id")
        if succ_tid not in target_tasks_by_id and pred_tid not in target_tasks_by_id:
            continue
        pred_t = all_tasks_by_id.get(pred_tid)
        succ_t = all_tasks_by_id.get(succ_tid)
        if not pred_t or not succ_t:
            continue
        day_hr = succ_t.get("day_hr") or 10.0
        lag_d = round(safe_float(pr.get("lag_hr_cnt"), 0.0) / day_hr, 1)
        rtype = (pr.get("pred_type") or "PR_FS").replace("PR_", "")
        rel_rows.append((
            pred_t["code"],
            pred_t["name"],
            succ_t["code"],
            succ_t["name"],
            rtype,
            lag_d,
            pred_t["is_crit"],
            1 if (pred_t["driving"] or succ_t["driving"]) else 0,
            pred_t["start"],
            pred_t["finish"],
            succ_t["start"],
            succ_t["finish"],
        ))

    # Build Resource rows for our 1,764 activities
    rsrc_rows = []
    for tr in raw_taskrsrcs:
        tid = tr.get("task_id")
        if tid not in target_tasks_by_id:
            continue
        tcode = target_tasks_by_id[tid]
        t_info = all_tasks_by_id.get(tid, {})
        day_hr = t_info.get("day_hr") or 10.0
        r_info = rsrcs.get(tr.get("rsrc_id"), {"short": "", "name": "", "type": "RT_Labor", "unit_id": None})
        r_short = r_info["short"]
        r_name = r_info["name"]
        id_name = f"{r_short}.{r_name}" if (r_short and r_name) else (r_short or r_name or "Resource")
        u_abbr = umeas.get(r_info["unit_id"], "")
        cpq = safe_float(tr.get("cost_per_qty"), 0.0)
        if cpq > 0:
            price_str = f"{int(cpq) if cpq == int(cpq) else round(cpq, 2)}"
        else:
            price_str = f"0/{u_abbr.lower()}*" if u_abbr else "0*"

        b_qty = round(safe_float(tr.get("target_qty"), 0.0), 2)
        a_qty = round(safe_float(tr.get("act_reg_qty"), 0.0) + safe_float(tr.get("act_ot_qty"), 0.0), 2)
        rem_qty = round(safe_float(tr.get("remain_qty"), b_qty), 2)
        rem_per_hr = safe_float(tr.get("remain_qty_per_hr"), 0.0)
        rem_per_d = round(rem_per_hr * day_hr, 1)
        rem_per_str = f"{int(rem_per_d) if rem_per_d == int(rem_per_d) else rem_per_d}/d"
        is_prim = 1 if (r_info["type"] == "RT_Labor") else 0

        if is_prim and tcode in task_meta_by_code and not task_meta_by_code[tcode]["primary_resource"]:
            task_meta_by_code[tcode]["primary_resource"] = id_name

        rsrc_rows.append((
            tcode,
            r_short,
            r_name,
            id_name,
            r_info["type"],
            u_abbr,
            price_str,
            "Price / Unit",
            "Resource",
            is_prim,
            b_qty,
            a_qty,
            rem_qty,
            rem_per_str,
            "",
            "",
        ))

    return task_meta_by_code, rel_rows, rsrc_rows


def main():
    print(f"Reading schedule and elements from: {BASELINE_XLSX}")
    df_r3 = pd.read_excel(BASELINE_XLSX, sheet_name="R3", header=13)
    df_el = pd.read_excel(BASELINE_XLSX, sheet_name="Elements", header=2)

    df_el_matched = df_el[df_el["WBS ID"].notna()].copy()
    df_el_matched["WBS ID"] = df_el_matched["WBS ID"].astype(str).str.strip()
    matched_wbs_codes = set(df_el_matched["WBS ID"].unique())
    el_counts_by_wbs = df_el_matched.groupby("WBS ID").size().to_dict()

    df_r3["WBS Code"] = df_r3["WBS Code"].fillna("").astype(str).str.strip()
    df_r3["WBS_Level_Str"] = df_r3["WBS Level"].fillna("").astype(str).str.strip()
    df_r3["Block/Villa"] = df_r3["Block/Villa"].fillna("").astype(str).str.strip()
    df_r3["In Timeline"] = df_r3["In Timeline"].fillna("").astype(str).str.strip()

    r3_sel = df_r3[
        (df_r3["WBS Code"].isin(matched_wbs_codes)) |
        ((df_r3["Block/Villa"] == "BA") & (df_r3["In Timeline"] == "Y"))
    ].copy()

    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    if (not os.path.exists(DB_PATH) or os.path.getsize(DB_PATH) == 0) and os.path.exists(DB_PATH + ".gz"):
        with gzip.open(DB_PATH + ".gz", "rb") as f_in, open(DB_PATH, "wb") as f_out:
            shutil.copyfileobj(f_in, f_out)

    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    cur = con.cursor()

    saved_act_progress = {}
    saved_el_progress = {}
    try:
        for row in cur.execute("SELECT * FROM schedule_activities WHERE actual_start IS NOT NULL OR actual_finish IS NOT NULL OR pct_physical > 0 OR remaining_d IS NOT NULL"):
            r = dict(row)
            saved_act_progress[r["activity_id"]] = r
    except sqlite3.OperationalError:
        pass

    try:
        for row in cur.execute("SELECT * FROM progress"):
            r = dict(row)
            if r.get("globalid") and r.get("activity_id"):
                saved_el_progress[(r["globalid"], r["activity_id"])] = r
    except sqlite3.OperationalError:
        pass

    cur.executescript(SCHEMA)

    # 1. Insert WBS Summary Nodes (WBS Level != 'Act')
    wbs_rows = r3_sel[r3_sel["WBS_Level_Str"].str.upper() != "ACT"].copy()
    wbs_name_map = {}
    wbs_inserted = 0

    for _, r in wbs_rows.iterrows():
        wcode = str(r["WBS Code"]).strip()
        if not wcode or wcode in wbs_name_map:
            continue
        act_id_val = str(r.get("Activity ID") or "").strip()
        act_name_val = str(r.get("Activity Name") or "").strip()
        wname = act_id_val if act_name_val in ["", "nan", "None"] else act_name_val
        wbs_name_map[wcode] = wname

        fl = str(r.get("Floor") or "FL").strip()
        fl_order = get_floor_sort_index(fl)
        dur = safe_float(r.get("Original Duration"), 0.0)
        flt = safe_float(r.get("Total Float"), 0.0)
        ifc_cnt = safe_int(r.get("IFCElementsCount"), el_counts_by_wbs.get(wcode, 0))
        if ifc_cnt == 0 and wcode in el_counts_by_wbs:
            ifc_cnt = el_counts_by_wbs[wcode]

        cur.execute("""
            INSERT INTO wbs_nodes (
                wbs_code, wbs_level, wbs_name, phase, trade, plot, block_villa, block_name,
                floor, floor_order, part, structural_element, bl_start, bl_finish,
                duration_d, total_float, is_critical, ifc_elements_count
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, (
            wcode,
            str(r.get("WBS Level") or "").strip(),
            wname,
            str(r.get("Phase") or "").strip(),
            str(r.get("Trade") or "").strip(),
            str(r.get("Plot") or "").strip(),
            str(r.get("Block/Villa") or "").strip(),
            str(r.get("Block/Villa Name") or "").strip(),
            fl,
            fl_order,
            str(r.get("Part") or "").strip(),
            str(r.get("Structural Element") or "").strip(),
            fmt_date(r.get("Start")),
            fmt_date(r.get("Finish")),
            dur,
            flt,
            1 if flt <= 0 else 0,
            ifc_cnt
        ))
        wbs_inserted += 1

    # 2. Collect Schedule Activities (WBS Level == 'Act') & Enrich from XER
    act_rows = r3_sel[r3_sel["WBS_Level_Str"].str.upper() == "ACT"].copy()
    target_codes = set(str(r.get("Activity ID") or "").strip() for _, r in act_rows.iterrows() if str(r.get("Activity ID") or "").strip())
    xer_meta, rel_rows, rsrc_rows = parse_xer_data(target_codes)

    acts_by_wbs = {}
    act_inserted = 0
    seen_act_ids = set()

    for _, r in act_rows.iterrows():
        aid = str(r.get("Activity ID") or "").strip()
        if not aid or aid in seen_act_ids:
            continue
        seen_act_ids.add(aid)

        wcode = str(r.get("WBS Code") or "").strip()
        aname = str(r.get("Activity Name") or aid).strip()
        scode, slabel, scolor = classify_stage(aname)
        fl = str(r.get("Floor") or "FL").strip()
        fl_order = get_floor_sort_index(fl)
        dur = safe_float(r.get("Original Duration"), 0.0)
        flt = safe_float(r.get("Total Float"), 0.0)
        bl_s = fmt_date(r.get("Start"))
        bl_f = fmt_date(r.get("Finish"))

        xm = xer_meta.get(aid, {})
        prev = saved_act_progress.get(aid, {})
        act_s = prev.get("actual_start")
        act_f = prev.get("actual_finish")
        pct = float(prev.get("pct_physical") or 0.0)
        rem_d = prev.get("remaining_d")
        if rem_d is None:
            rem_d = round(max(0.0, dur * (1.0 - pct / 100.0)), 1)

        status_code = "TK_Complete" if pct >= 100 else ("TK_Active" if (pct > 0 or act_s) else xm.get("status_code", "TK_NotStart"))

        act_dict = {
            "activity_id": aid,
            "wbs_code": wcode,
            "activity_name": aname,
            "stage_code": scode,
            "stage_label": slabel,
            "stage_color": scolor,
            "block_villa": str(r.get("Block/Villa") or "").strip(),
            "floor": fl,
            "floor_order": fl_order,
            "part": str(r.get("Part") or "").strip(),
            "structural_element": str(r.get("Structural Element") or "").strip(),
            "bl_start": bl_s,
            "bl_finish": bl_f,
            "original_duration": dur,
            "total_float": xm.get("total_float", flt),
        }
        acts_by_wbs.setdefault(wcode, []).append(act_dict)

        cur.execute("""
            INSERT INTO schedule_activities (
                activity_id, wbs_code, activity_name, stage_code, stage_label, stage_color,
                block_villa, floor, floor_order, part, structural_element,
                bl_start, bl_finish, original_duration, total_float, free_float, is_critical,
                actual_start, actual_finish, pct_physical, schedule_pct, remaining_d,
                activity_type, duration_type, complete_pct_type, calendar_name, day_hr_cnt,
                responsible_manager, primary_resource, status_code,
                cstr_type, cstr_date, cstr_type2, cstr_date2, expect_end_date, suspend_date, resume_date,
                budgeted_labor_units, actual_labor_units, remaining_labor_units, at_complete_labor_units,
                updated_at, updated_by
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, (
            aid, wcode, aname, scode, slabel, scolor,
            act_dict["block_villa"], fl, fl_order, act_dict["part"], act_dict["structural_element"],
            bl_s, bl_f, dur, act_dict["total_float"], xm.get("free_float", 0.0),
            xm.get("is_critical", 1 if flt <= 0 else 0),
            act_s, act_f, pct, pct, rem_d,
            xm.get("activity_type", "Task Dependent"),
            xm.get("duration_type", "Fixed Duration & Units"),
            xm.get("complete_pct_type", "Physical"),
            xm.get("calendar_name", "Afrexim - 6 Days 01"),
            xm.get("day_hr_cnt", 10.0),
            xm.get("responsible_manager", "T-Afrexim Bank"),
            xm.get("primary_resource", ""),
            status_code,
            xm.get("cstr_type", "< None >"),
            xm.get("cstr_date"),
            xm.get("cstr_type2", "< None >"),
            xm.get("cstr_date2"),
            xm.get("expect_end_date"),
            xm.get("suspend_date"),
            xm.get("resume_date"),
            xm.get("budgeted_labor_units", 0.0),
            xm.get("actual_labor_units", 0.0),
            xm.get("remaining_labor_units", 0.0),
            xm.get("at_complete_labor_units", 0.0),
            prev.get("updated_at"), prev.get("updated_by")
        ))
        act_inserted += 1

    # 3. Insert Predecessor / Successor Relationships & Resources
    if rel_rows:
        cur.executemany("""
            INSERT INTO activity_relationships (
                pred_activity_id, pred_activity_name, succ_activity_id, succ_activity_name,
                rel_type, lag_days, is_critical, is_driving,
                pred_start, pred_finish, succ_start, succ_finish
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
        """, rel_rows)

    if rsrc_rows:
        cur.executemany("""
            INSERT INTO activity_resources (
                activity_id, rsrc_short_name, rsrc_name, rsrc_id_name, rsrc_type,
                unit_abbrev, price_per_unit, rate_type, rate_source, is_primary,
                budgeted_units, actual_units, remaining_units, remaining_per_time,
                role_name, cost_account
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, rsrc_rows)

    # 4. Expand matched BIM Elements across their WBS stage activities
    cur.execute("DELETE FROM progress")
    el_stage_rows = []
    progress_rows = []
    eid_counter = 1

    for _, er in df_el_matched.iterrows():
        wcode = str(er.get("WBS ID") or "").strip()
        wbs_acts = acts_by_wbs.get(wcode, [])
        if not wbs_acts:
            continue

        guid = str(er.get("GlobalId") or "").strip()
        model_blk = str(er.get("Block") or "Block A").strip()
        bvilla = str(er.get("Block/Villa") or "BA").strip()
        zid = str(er.get("Zone ID") or "").strip()
        zgrp = str(er.get("Zone Group") or "").strip()
        fl = str(er.get("Floor") or er.get("Floor Group") or "FL").strip()
        fl_order = get_floor_sort_index(fl)
        part = str(er.get("Part") or "").strip()
        struct_el = str(er.get("Structural Element") or er.get("Sub-group") or "").strip()
        cls_grp = str(er.get("Classification") or "").strip()
        ifc_cls = str(er.get("IFC Class") or "").strip()
        type_rev = str(er.get("Type (Revit)") or "").strip()
        tag = str(er.get("Tag") or er.get("Revit ID") or "").strip()
        mark = str(er.get("Mark / Reference") or "").strip()
        storey = str(er.get("IFC Storey") or fl).strip()
        unit = str(er.get("Unit") or "m3").strip()
        vol = safe_float(er.get("Volume (m3)"), 0.0)
        wgroup = wbs_name_map.get(wcode, wcode)

        for act in wbs_acts:
            aid = act["activity_id"]
            el_stage_rows.append((
                eid_counter,
                model_blk,
                bvilla,
                wcode,
                wgroup,
                struct_el,
                aid,
                act["activity_name"],
                act["stage_code"],
                act["stage_label"],
                act["stage_color"],
                act["bl_start"],
                act["bl_finish"],
                act["original_duration"],
                act["total_float"],
                zid,
                zgrp,
                fl,
                fl_order,
                part,
                struct_el,
                cls_grp,
                guid,
                ifc_cls,
                type_rev,
                tag,
                mark,
                storey,
                unit,
                vol if vol > 0 else 1.0,
                vol,
                "Source-confirmed"
            ))

            prev_p = saved_el_progress.get((guid, aid))
            if prev_p and (prev_p.get("actual_start") or prev_p.get("actual_finish") or (prev_p.get("pct_physical") or 0) > 0):
                pct_val = prev_p.get("pct_physical")
                rem_val = prev_p.get("remaining_d")
                if rem_val is None and pct_val is not None:
                    rem_val = round(max(0.0, act["original_duration"] * (1.0 - float(pct_val) / 100.0)), 1)
                progress_rows.append((
                    eid_counter,
                    guid,
                    aid,
                    prev_p.get("actual_start"),
                    prev_p.get("actual_finish"),
                    pct_val,
                    rem_val,
                    prev_p.get("qty_actual"),
                    prev_p.get("updated_at"),
                    prev_p.get("updated_by") or "seed"
                ))
            eid_counter += 1

    cur.executemany("""
        INSERT INTO elements (
            id, model, block_villa, wbs_code, wbs_group, wbs_l6,
            activity_id, activity_name, stage_code, stage_label, stage_color,
            bl_start, bl_finish, duration_d, total_float,
            zone_id, zone_group, floor_group, floor_order, part,
            structural_element, classification, globalid, ifc_class, type_revit,
            tag, mark_ref, ifc_storey, unit, qty, volume_m3, confidence
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
    """, el_stage_rows)

    if progress_rows:
        cur.executemany("""
            INSERT INTO progress (
                element_id, globalid, activity_id, actual_start, actual_finish,
                pct_physical, remaining_d, qty_actual, updated_at, updated_by
            ) VALUES (?,?,?,?,?,?,?,?,?,?)
        """, progress_rows)

    dd = "2025-11-24"
    cur.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('data_date', ?)", (dd,))

    con.commit()
    n_guids = cur.execute("SELECT COUNT(DISTINCT globalid) FROM elements").fetchone()[0]
    con.close()

    gz_path = DB_PATH + ".gz"
    with open(DB_PATH, "rb") as f_in, gzip.open(gz_path, "wb", compresslevel=9) as f_out:
        shutil.copyfileobj(f_in, f_out)

    print(f"OK {DB_PATH} (+ {gz_path} {os.path.getsize(gz_path)/1e6:.2f} MB for Vercel)")
    print(f"   WBS summary nodes:       {wbs_inserted:,}")
    print(f"   Schedule 'Act' tasks:    {act_inserted:,}")
    print(f"   P6 Relationships:        {len(rel_rows):,}")
    print(f"   P6 Resource assignments: {len(rsrc_rows):,}")
    print(f"   Distinct BIM elements:   {n_guids:,}")
    print(f"   Element-stage rows:      {len(el_stage_rows):,}")

if __name__ == "__main__":
    main()
