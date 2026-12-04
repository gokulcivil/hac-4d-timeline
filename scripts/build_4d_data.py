#!/usr/bin/env python3
r"""
build_4d_data.py - Extract full-project geometry & WBS mappings from:
  `D:\HAC\Programmes\34.timeline\Combined\Structural\output\web\SSC_Combined_lean_viewer.html`
join with the WBS groups & P6 activities in `django_4d_tracker/db/tracker.sqlite3`
(seeded from `xer/Baseline R3 Structural Activities.xlsx`),
and generate procedural Cuplock Slab Scaffolding for B1, GF, and 1F..URF Slabs.

Outputs:
  `django_4d_tracker/static/viewer/combined_4d_payload.js`
Does NOT modify any files outside `django_4d_tracker/`.
"""
import os
import re
import json
import gzip
import base64
import sqlite3
import time
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
DJANGO_ROOT = os.path.abspath(os.path.join(HERE, ".."))
PROJECT_ROOT = os.path.abspath(os.path.join(DJANGO_ROOT, ".."))
LEAN_VIEWER_HTML = os.path.join(PROJECT_ROOT, "Combined", "Structural", "output", "web", "SSC_Combined_lean_viewer.html")
DB_PATH = os.path.join(DJANGO_ROOT, "db", "tracker.sqlite3")
OUT_JS = os.path.join(DJANGO_ROOT, "static", "viewer", "combined_4d_payload.js")

CANONICAL_STOREYS = ["FL", "B2", "SOG", "B1", "GF", "1F", "2F", "3F", "4F", "5F", "RF", "URF"]

# Stage Bucket (0: Formwork/Scaffolding/VR/Insul, 1: Rebar/Embed, 2: Pouring, 3: Curing/De-shuttering)
STAGE_BUCKET_MAP = {
    "VR": 0,
    "SCAF": 0,
    "FW": 0,
    "INSUL": 0,
    "REINF": 1,
    "EMBED": 1,
    "POUR": 2,
    "CURE": 3,
    "DS": 3,
    "OTHER": 0,
}

STAGE_RANK_MAP = {
    "VR": 0,
    "SCAF": 0,
    "INSUL": 1,
    "FW": 1,
    "REINF": 2,
    "EMBED": 3,
    "POUR": 4,
    "CURE": 5,
    "DS": 6,
    "OTHER": 1,
}

# Cuplock post spacing (m): 2.0m for basement/podium (OR7/RMA) and 1.8m for tower floors (BA/BB/BC)
STEP_TOWER = 1.8
STEP_PODIUM = 2.4


def _inside_triangles_2d(px, pz, tri):
    """px, pz: (N,), tri: (M, 3, 2) XZ triangles -> bool (N,) inside any triangle."""
    res = np.zeros(len(px), dtype=bool)
    if len(tri) == 0 or len(px) == 0:
        return res
    a, b, c = tri[:, 0], tri[:, 1], tri[:, 2]
    den = (b[:, 1] - c[:, 1]) * (a[:, 0] - c[:, 0]) + (c[:, 0] - b[:, 0]) * (a[:, 1] - c[:, 1])
    ok = np.abs(den) > 1e-6
    a, b, c, den = a[ok], b[ok], c[ok], den[ok]
    if len(den) == 0:
        return res
    for i in range(0, len(px), 500):
        x = px[i:i + 500, None]
        z = pz[i:i + 500, None]
        l1 = ((b[:, 1] - c[:, 1]) * (x - c[:, 0]) + (c[:, 0] - b[:, 0]) * (z - c[:, 1])) / den
        l2 = ((c[:, 1] - a[:, 1]) * (x - c[:, 0]) + (a[:, 0] - c[:, 0]) * (z - c[:, 1])) / den
        res[i:i + 500] = ((l1 >= -1e-5) & (l2 >= -1e-5) & (1.0 - l1 - l2 >= -1e-5)).any(axis=1)
    return res


def b64_arr(arr):
    return base64.b64encode(np.ascontiguousarray(arr).tobytes()).decode("ascii")


def main():
    t0 = time.time()
    print(f"Extracting geometry & WBS map from: {LEAN_VIEWER_HTML}")
    with open(LEAN_VIEWER_HTML, "r", encoding="utf-8", errors="ignore") as f:
        html_txt = f.read()

    m = re.search(r'<script id="data"[^>]*>(.*?)</script>', html_txt, re.S)
    assert m, "Could not find <script id='data'> in SSC_Combined_lean_viewer.html"
    D_lean = json.loads(m.group(1))

    pos_raw = np.frombuffer(gzip.decompress(base64.b64decode(D_lean["positions"])), "<u2").reshape(-1, 3)
    idx_raw = np.frombuffer(gzip.decompress(base64.b64decode(D_lean["indices"])), "<u2")
    inst_raw = np.frombuffer(gzip.decompress(base64.b64decode(D_lean["instances"])), "<f4").reshape(-1, 12)
    man = json.loads(gzip.decompress(base64.b64decode(D_lean["manifest"])).decode("utf-8"))
    els = json.loads(gzip.decompress(base64.b64decode(D_lean["elements"])).decode("utf-8"))
    wbs_existing = D_lean["wbs"]["existing"] if D_lean.get("wbs") else {}

    # Connect to Django SQLite DB
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    cur = con.cursor()

    # Load WBS nodes ordered by floor_order, block_villa, bl_start, wbs_code
    wbs_rows = [dict(r) for r in cur.execute("""
        SELECT * FROM wbs_nodes ORDER BY floor_order, block_villa, bl_start, wbs_code
    """).fetchall()]
    wbs_index_by_code = {r["wbs_code"]: i for i, r in enumerate(wbs_rows)}

    # Load all 'Act' activities (excluding 'Summary' hammock bars for 4D stage timing, but keeping flag)
    act_rows = [dict(r) for r in cur.execute("""
        SELECT * FROM schedule_activities ORDER BY floor_order, bl_start, activity_id
    """).fetchall()]

    # Also check elements table in DB for any GlobalId -> wbs_code mappings
    db_guid_wbs = dict(cur.execute("SELECT DISTINCT globalid, wbs_code FROM elements WHERE globalid IS NOT NULL AND wbs_code IS NOT NULL").fetchall())

    def get_wbs_code(e):
        g = e.get("guid")
        pg = e.get("pguid")
        return wbs_existing.get(g) or (pg and wbs_existing.get(pg)) or db_guid_wbs.get(g) or (pg and db_guid_wbs.get(pg)) or ""

    # Determine slab base/top elevations per (block, floor) for cuplock scaffolding
    # Three.js Y-up coordinate: world Y = M[8]*x + M[9]*y + M[10]*zz + M[11]
    # Note: e['zmin'] and e['zmax'] in viewer_data are already in world vertical metres!
    floor_top_by_blk = {}
    for blk in ["OR7", "Block A", "Block B", "Block C"]:
        for fg in CANONICAL_STOREYS:
            slabs = [e for e in els if e.get("geom") is not False and not e.get("vp") and e.get("cls") == "IfcSlab" and e.get("fg") == fg and (e.get("blk") == blk or blk == "OR7")]
            if slabs:
                zmaxs = [e["zmax"] for e in slabs if e.get("zmax") is not None]
                zmins = [e["zmin"] for e in slabs if e.get("zmin") is not None]
                if zmaxs and zmins:
                    floor_top_by_blk[(blk, fg)] = (float(np.median(zmins)), float(np.median(zmaxs)))

    def get_support_base_y(blk, fg, soffit_y):
        """
        Determines the base elevation (m) on which cuplock scaffolding posts stand for a given (blk, fg):
        - B1 Slab: stands on top of B2 / SOG / FL slab below (~-8.80m to -9.20m)
        - GF Slab: stands on top of B1 slab below (~-4.50m)
        - 1F Slab: stands on top of GF slab below (~+0.80m or block GF slab)
        - 2F..URF Slabs: stands on top of the floor slab immediately below in the same block
        """
        if fg == "B1":
            for cand in [(blk, "B2"), ("OR7", "B2"), ("OR7", "SOG"), ("OR7", "FL")]:
                if cand in floor_top_by_blk and floor_top_by_blk[cand][1] < soffit_y - 1.5:
                    return max(floor_top_by_blk[cand][1], soffit_y - 4.6)
            return soffit_y - 4.2
        if fg == "GF":
            for cand in [(blk, "B1"), ("OR7", "B1")]:
                if cand in floor_top_by_blk and floor_top_by_blk[cand][1] < soffit_y - 1.5:
                    return floor_top_by_blk[cand][1]
            return soffit_y - 4.8
        if fg in CANONICAL_STOREYS:
            idx = CANONICAL_STOREYS.index(fg)
            for prev_idx in range(idx - 1, -1, -1):
                prev_fg = CANONICAL_STOREYS[prev_idx]
                for b_cand in [blk, "OR7"]:
                    if (b_cand, prev_fg) in floor_top_by_blk:
                        top_prev = floor_top_by_blk[(b_cand, prev_fg)][1]
                        if 1.8 <= (soffit_y - top_prev) <= 7.5:
                            return top_prev
        return soffit_y - 3.8

    # Identify all WBS groups that have a non-summary Slab Scaffolding activity (including B1, GF, 1F..URF)
    slab_scaf_groups = set()
    for a in act_rows:
        if "summary" in (a["activity_name"] or "").lower():
            continue
        if a["stage_code"] == "SCAF" and a["wbs_code"] in wbs_index_by_code:
            w_node = wbs_rows[wbs_index_by_code[a["wbs_code"]]]
            if w_node["structural_element"] == "Slab" and w_node["floor"] in ["B1", "GF", "1F", "2F", "3F", "4F", "5F", "RF", "URF"]:
                slab_scaf_groups.add(wbs_index_by_code[a["wbs_code"]])

    # Collect world-space XZ triangles for each Slab WBS group that needs cuplock scaffolding
    slab_tris_by_g = {g: [] for g in slab_scaf_groups}
    slab_zmins_by_g = {g: [] for g in slab_scaf_groups}
    slab_blk_fg_by_g = {}

    vis_els = [e for e in els if e.get("geom") is not False and not e.get("vp")]
    el_wbs_group_idx = []
    global_min = np.array([1e9, 1e9, 1e9], dtype=np.float64)
    global_max = np.array([-1e9, -1e9, -1e9], dtype=np.float64)

    for e in vis_els:
        wcode = get_wbs_code(e)
        g_idx = wbs_index_by_code.get(wcode, -1)
        el_wbs_group_idx.append(g_idx)

        m_info = man["meshes"][e["mesh"]]
        M = inst_raw[e["i"]]
        v_start, nv = m_info["v"], m_info["nv"]
        i_start, ni = m_info["i"], m_info["ni"]

        q_verts = pos_raw[v_start:v_start + nv].astype(np.float32) / 65535.0
        local_xyz = np.array(m_info["min"], dtype=np.float32) + q_verts * np.array(m_info["size"], dtype=np.float32)
        lx, ly, lz = local_xyz[:, 0], local_xyz[:, 1], local_xyz[:, 2]

        # Transform to Three.js Y-up coordinates (wx, wy, wz)
        wx = M[0] * lx + M[1] * ly + M[2] * lz + M[3]
        wy = M[8] * lx + M[9] * ly + M[10] * lz + M[11]
        wz = -(M[4] * lx + M[5] * ly + M[6] * lz + M[7])

        if len(wx):
            global_min = np.minimum(global_min, [wx.min(), wy.min(), wz.min()])
            global_max = np.maximum(global_max, [wx.max(), wy.max(), wz.max()])

        if g_idx in slab_tris_by_g and e.get("cls") == "IfcSlab":
            tri_idx = idx_raw[i_start:i_start + ni].reshape(-1, 3)
            xz = np.stack([wx, wz], axis=1)
            slab_tris_by_g[g_idx].append(xz[tri_idx])
            if e.get("zmin") is not None:
                slab_zmins_by_g[g_idx].append(float(e["zmin"]))
            else:
                slab_zmins_by_g[g_idx].append(float(wy.min()))
            slab_blk_fg_by_g[g_idx] = (e.get("blk") or "OR7", wbs_rows[g_idx]["floor"])

    # Generate Cuplock Scaffolding posts for all B1, GF, 1F..URF Slab WBS groups
    scaf_groups_out = []
    total_posts = 0
    for g_idx in sorted(slab_scaf_groups):
        tri_list = slab_tris_by_g[g_idx]
        if not tri_list:
            continue
        T = np.concatenate(tri_list, axis=0)
        soffit_y = float(np.median(slab_zmins_by_g[g_idx]))
        blk, fg = slab_blk_fg_by_g.get(g_idx, ("OR7", wbs_rows[g_idx]["floor"]))
        base_y = get_support_base_y(blk, fg, soffit_y)
        if soffit_y - base_y < 1.2:
            base_y = soffit_y - 3.5

        step = STEP_PODIUM if blk == "OR7" or fg in ["B1", "GF"] else STEP_TOWER
        x0, x1 = float(T[..., 0].min()) + step * 0.5, float(T[..., 0].max())
        z0, z1 = float(T[..., 1].min()) + step * 0.5, float(T[..., 1].max())
        if x1 <= x0 or z1 <= z0:
            continue

        gx, gz = np.meshgrid(np.arange(x0, x1, step), np.arange(z0, z1, step), indexing="ij")
        px, pz = gx.ravel(), gz.ravel()
        keep = _inside_triangles_2d(px, pz, T)
        px, pz = px[keep], pz[keep]
        if len(px) == 0:
            continue

        ix = np.round((px - x0) / step).astype(int)
        iz = np.round((pz - z0) / step).astype(int)
        have = set(zip(ix.tolist(), iz.tolist()))
        flag = np.array([
            (1 if (a + 1, b) in have else 0) | (2 if (a, b + 1) in have else 0)
            for a, b in zip(ix.tolist(), iz.tolist())
        ], dtype=np.uint8)

        scaf_groups_out.append({
            "g": g_idx,
            "step": step,
            "base": round(base_y, 3),
            "top": round(soffit_y, 3),
            "x": px.astype(np.float32),
            "z": pz.astype(np.float32),
            "f": flag,
        })
        total_posts += len(px)

    # Quantize scaffolding X and Z to uint16 within global_min..global_max
    dx = max(1.0, float(global_max[0] - global_min[0]))
    dz = max(1.0, float(global_max[2] - global_min[2]))
    qx_all = np.concatenate([
        np.round((d["x"] - global_min[0]) / dx * 65535.0).clip(0, 65535).astype("<u2")
        for d in scaf_groups_out
    ]) if scaf_groups_out else np.zeros(0, dtype="<u2")
    qz_all = np.concatenate([
        np.round((d["z"] - global_min[2]) / dz * 65535.0).clip(0, 65535).astype("<u2")
        for d in scaf_groups_out
    ]) if scaf_groups_out else np.zeros(0, dtype="<u2")
    f_all = np.concatenate([d["f"] for d in scaf_groups_out]) if scaf_groups_out else np.zeros(0, dtype=np.uint8)

    # Build compact WBS groups & leaf activities payload for the 4D Control Room
    groups_payload = []
    for i, w in enumerate(wbs_rows):
        groups_payload.append({
            "i": i,
            "code": w["wbs_code"],
            "name": w["wbs_name"],
            "path": w["wbs_path"] or w["wbs_name"],
            "seq": w["xer_seq_order"],
            "level": w["wbs_level"],
            "blk": w["block_villa"],
            "floor": w["floor"],
            "floor_order": w["floor_order"],
            "part": w["part"],
            "el": w["structural_element"],
            "bl_s": w["bl_start"],
            "bl_f": w["bl_finish"],
            "dur": w["duration_d"],
            "flt": w["total_float"],
            "crit": bool(w["is_critical"]),
            "ifc_cnt": w["ifc_elements_count"],
            "ifc_m3": round(float(w["ifc_conc_m3"] or 0.0), 2),
            "xer_m3": round(float(w["xer_conc_m3"] or 0.0), 2),
            "cost": round(float(w["budgeted_cost"] or 0.0), 2),
        })

    acts_payload = []
    for a in act_rows:
        g_idx = wbs_index_by_code.get(a["wbs_code"], -1)
        if g_idx < 0:
            continue
        is_sum = "summary" in (a["activity_name"] or "").lower()
        scode = a["stage_code"]
        acts_payload.append({
            "id": a["activity_id"],
            "name": a["activity_name"],
            "wbs": a["wbs_code"],
            "g": g_idx,
            "st": STAGE_BUCKET_MAP.get(scode, 0),
            "rank": STAGE_RANK_MAP.get(scode, 1),
            "scode": scode,
            "slabel": a["stage_label"],
            "scolor": a["stage_color"],
            "blk": a["block_villa"],
            "floor": a["floor"],
            "part": a["part"],
            "el": a["structural_element"],
            "bl_s": a["bl_start"],
            "bl_f": a["bl_finish"],
            "act_s": a["actual_start"],
            "act_f": a["actual_finish"],
            "fc_s": (a["forecast_start"] if "forecast_start" in a.keys() else None) or a["bl_start"],
            "fc_f": (a["forecast_finish"] if "forecast_finish" in a.keys() else None) or a["bl_finish"],
            "dur": a["original_duration"],
            "rem": a["remaining_d"],
            "flt": a["total_float"],
            "crit": bool(a["is_critical"]),
            "pct": a["pct_physical"] or 0.0,
            "pqty": round(float(a["planned_qty"] or 0.0), 2),
            "aqty": round(float(a["actual_qty"] or 0.0), 2),
            "unit": a["qty_unit"] or "m3",
            "cost": round(float(a["budgeted_cost"] or 0.0), 2),
            "acost": round(float(a["actual_cost"] or 0.0), 2),
            "is_sum": is_sum,
        })

    dd_row = cur.execute("SELECT value FROM settings WHERE key='data_date'").fetchone()
    data_date = dd_row[0] if dd_row else "2026-09-15"
    con.close()

    payload = {
        "title": "Afreximbank HQ · Combined Structure 4D Timeline (OR7 + Block A/B/C)",
        "data_date": data_date,
        "min": [round(float(x), 3) for x in global_min],
        "max": [round(float(x), 3) for x in global_max],
        "storeys": CANONICAL_STOREYS,
        "positions": D_lean["positions"],
        "indices": D_lean["indices"],
        "instances": D_lean["instances"],
        "manifest": D_lean["manifest"],
        "elements": D_lean["elements"],
        "wbs_existing": wbs_existing,
        "groups": groups_payload,
        "acts": acts_payload,
        "scaf": {
            "g": [d["g"] for d in scaf_groups_out],
            "step": [d["step"] for d in scaf_groups_out],
            "base": [d["base"] for d in scaf_groups_out],
            "top": [d["top"] for d in scaf_groups_out],
            "n": [len(d["x"]) for d in scaf_groups_out],
            "x": b64_arr(qx_all),
            "z": b64_arr(qz_all),
            "f": b64_arr(f_all),
        }
    }

    os.makedirs(os.path.dirname(OUT_JS), exist_ok=True)
    with open(OUT_JS, "w", encoding="utf-8") as f:
        f.write("window.__COMBINED_4D_DATA__ = ")
        json.dump(payload, f, separators=(",", ":"))
        f.write(";\n")

    scaf_floors = sorted(list({wbs_rows[d["g"]]["floor"] for d in scaf_groups_out}))
    print(f"OK {OUT_JS} ({os.path.getsize(OUT_JS)/1e6:.2f} MB in {time.time()-t0:.1f}s)")
    print(f"   WBS groups:         {len(groups_payload):,}")
    print(f"   Activities ('Act'): {len(acts_payload):,} ({sum(1 for a in acts_payload if not a['is_sum']):,} non-summary stage tasks)")
    print(f"   Cuplock scaffold:   {total_posts:,} posts across {len(scaf_groups_out)} Slab WBS groups on floors {scaf_floors}")


if __name__ == "__main__":
    main()
