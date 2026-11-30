#!/usr/bin/env python3
r"""
seed_db.py - Build the Django 4D Timeline & Element Tracker database
(`django_4d_tracker/db/tracker.sqlite3`) from:
  `D:\HAC\Programmes\34.timeline\xer\Baseline R3 Structural Activities.xlsx`
  (Sheets: `R3` for schedule hierarchy and `Elements` for WBS-matched BIM elements).

Does NOT touch any files outside `django_4d_tracker/`.
"""
import os
import re
import sqlite3
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
DJANGO_ROOT = os.path.abspath(os.path.join(HERE, ".."))
PROJECT_ROOT = os.path.abspath(os.path.join(DJANGO_ROOT, ".."))
BASELINE_XLSX = os.path.join(PROJECT_ROOT, "xer", "Baseline R3 Structural Activities.xlsx")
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
    (r"curing", "CURE", "Curing", "#10b981"),
    (r"de-?shutter", "DS", "De-Shuttering", "#64748b"),
]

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
  id                 INTEGER PRIMARY KEY AUTOINCREMENT,
  activity_id        TEXT NOT NULL UNIQUE,
  wbs_code           TEXT,
  activity_name      TEXT,
  stage_code         TEXT,
  stage_label        TEXT,
  stage_color        TEXT,
  block_villa        TEXT,
  floor              TEXT,
  floor_order        INTEGER,
  part               TEXT,
  structural_element TEXT,
  bl_start           TEXT,
  bl_finish          TEXT,
  original_duration  REAL,
  total_float        REAL,
  is_critical        INTEGER,
  actual_start       TEXT,
  actual_finish      TEXT,
  pct_physical       REAL DEFAULT 0,
  remaining_d        REAL,
  updated_at         TEXT,
  updated_by         TEXT
);
CREATE INDEX idx_act_wbs ON schedule_activities(wbs_code);
CREATE INDEX idx_act_floor ON schedule_activities(floor_order, floor);
CREATE INDEX idx_act_stage ON schedule_activities(stage_code);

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

    # 2. Insert Schedule Activities (WBS Level == 'Act')
    act_rows = r3_sel[r3_sel["WBS_Level_Str"].str.upper() == "ACT"].copy()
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

        prev = saved_act_progress.get(aid, {})
        act_s = prev.get("actual_start")
        act_f = prev.get("actual_finish")
        pct = float(prev.get("pct_physical") or 0.0)
        rem_d = prev.get("remaining_d")
        if rem_d is None:
            rem_d = round(max(0.0, dur * (1.0 - pct / 100.0)), 1)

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
            "total_float": flt,
        }
        acts_by_wbs.setdefault(wcode, []).append(act_dict)

        cur.execute("""
            INSERT INTO schedule_activities (
                activity_id, wbs_code, activity_name, stage_code, stage_label, stage_color,
                block_villa, floor, floor_order, part, structural_element,
                bl_start, bl_finish, original_duration, total_float, is_critical,
                actual_start, actual_finish, pct_physical, remaining_d, updated_at, updated_by
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, (
            aid, wcode, aname, scode, slabel, scolor,
            act_dict["block_villa"], fl, fl_order, act_dict["part"], act_dict["structural_element"],
            bl_s, bl_f, dur, flt, 1 if flt <= 0 else 0,
            act_s, act_f, pct, rem_d, prev.get("updated_at"), prev.get("updated_by")
        ))
        act_inserted += 1

    # 3. Expand matched BIM Elements across their WBS stage activities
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

    dd = cur.execute("SELECT MIN(bl_start) FROM schedule_activities WHERE bl_start IS NOT NULL").fetchone()[0] or "2026-06-25"
    cur.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('data_date', ?)", (dd,))

    con.commit()
    n_guids = cur.execute("SELECT COUNT(DISTINCT globalid) FROM elements").fetchone()[0]
    con.close()

    # Also write compressed tracker.sqlite3.gz for lightweight Vercel serverless deployment
    import gzip, shutil
    gz_path = DB_PATH + ".gz"
    with open(DB_PATH, "rb") as f_in, gzip.open(gz_path, "wb", compresslevel=9) as f_out:
        shutil.copyfileobj(f_in, f_out)

    print(f"OK {DB_PATH} (+ {gz_path} {os.path.getsize(gz_path)/1e6:.2f} MB for Vercel)")
    print(f"   WBS summary nodes:       {wbs_inserted:,}")
    print(f"   Schedule 'Act' tasks:    {act_inserted:,}")
    print(f"   Distinct BIM elements:   {n_guids:,}")
    print(f"   Element-stage rows:      {len(el_stage_rows):,}")

if __name__ == "__main__":
    main()
