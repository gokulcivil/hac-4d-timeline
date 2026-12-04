import gzip
import io
import json
from datetime import datetime
from django.shortcuts import render
from django.http import JsonResponse, HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.db import connection
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter


def dictfetchall(cursor):
    columns = [col[0] for col in cursor.description]
    return [dict(zip(columns, row)) for row in cursor.fetchall()]


def _fmt_iso(val):
    if val is None:
        return None
    if hasattr(val, "strftime"):
        return val.strftime("%Y-%m-%d")
    s = str(val).strip()
    if not s or s.lower() in ("none", "nan", "null"):
        return None
    return s[:10]


def _safe_float(val):
    if val in (None, ""):
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def _compute_schedule_pct(bl_start, bl_finish, ref_date):
    """Computes Primavera P6 Schedule % Complete for a baseline activity as of ref_date."""
    if not bl_start or not ref_date:
        return 0.0
    bf = bl_finish or bl_start
    if bf <= ref_date:
        return 100.0
    if bl_start > ref_date:
        return 0.0
    try:
        d0 = datetime.strptime(bl_start[:10], "%Y-%m-%d")
        d1 = datetime.strptime(bf[:10], "%Y-%m-%d")
        dr = datetime.strptime(ref_date[:10], "%Y-%m-%d")
        span = max(1, (d1 - d0).days + 1)
        elapsed = max(0, (dr - d0).days + 1)
        return round(min(100.0, max(0.0, (elapsed / span) * 100.0)), 2)
    except Exception:
        return 0.0


def _ensure_snapshot_tables(cur):
    """
    Ensures the 3-slot Updated Schedule Snapshot schema and forecast date columns exist,
    and preserves any existing imported XER actuals into Slot 1 if no snapshots exist yet.
    """
    cur.execute("""
        CREATE TABLE IF NOT EXISTS schedule_snapshots (
            slot              INTEGER PRIMARY KEY,
            name              TEXT NOT NULL,
            data_date         TEXT,
            source_filename   TEXT DEFAULT '',
            updated_at        TEXT,
            activities_count  INTEGER DEFAULT 0,
            completed_count   INTEGER DEFAULT 0,
            in_progress_count INTEGER DEFAULT 0
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS snapshot_activities (
            slot            INTEGER NOT NULL,
            activity_id     TEXT NOT NULL,
            wbs_code        TEXT,
            actual_start    TEXT,
            actual_finish   TEXT,
            forecast_start  TEXT,
            forecast_finish TEXT,
            pct_physical    REAL DEFAULT 0,
            schedule_pct    REAL DEFAULT 0,
            remaining_d     REAL DEFAULT 0,
            actual_qty      REAL DEFAULT 0,
            actual_cost     REAL DEFAULT 0,
            total_float     REAL DEFAULT 0,
            free_float      REAL DEFAULT 0,
            status_code     TEXT DEFAULT 'TK_NotStart',
            PRIMARY KEY (slot, activity_id)
        )
    """)
    cur.execute("CREATE INDEX IF NOT EXISTS idx_snap_acts_slot ON snapshot_activities(slot)")

    # Ensure forecast_start & forecast_finish columns exist on schedule_activities
    cur.execute("PRAGMA table_info(schedule_activities)")
    cols = {r[1] for r in cur.fetchall()}
    if "forecast_start" not in cols:
        cur.execute("ALTER TABLE schedule_activities ADD COLUMN forecast_start TEXT")
    if "forecast_finish" not in cols:
        cur.execute("ALTER TABLE schedule_activities ADD COLUMN forecast_finish TEXT")

    # Seed Slot 1 automatically if DB already has imported XER actuals but no snapshots yet
    cur.execute("SELECT COUNT(*) FROM schedule_snapshots")
    if cur.fetchone()[0] == 0:
        cur.execute("""
            SELECT COUNT(*),
                   SUM(CASE WHEN COALESCE(pct_physical,0) >= 100 THEN 1 ELSE 0 END),
                   SUM(CASE WHEN COALESCE(pct_physical,0) > 0 AND COALESCE(pct_physical,0) < 100 THEN 1 ELSE 0 END)
            FROM schedule_activities
            WHERE COALESCE(pct_physical, 0) > 0 OR actual_start IS NOT NULL OR updated_by = 'xer_import'
        """)
        n_upd, n_done, n_wip = cur.fetchone()
        if (n_upd or 0) > 0:
            cur.execute("SELECT value FROM settings WHERE key='data_date'")
            row_dd = cur.fetchone()
            dd = row_dd[0] if row_dd else "2026-11-30"
            now = datetime.now().isoformat(timespec="seconds")
            cur.execute("""
                INSERT OR REPLACE INTO schedule_snapshots
                (slot, name, data_date, source_filename, updated_at, activities_count, completed_count, in_progress_count)
                VALUES (1, %s, %s, 'Imported P6 XER', %s, %s, %s, %s)
            """, [f"Updated Schedule 1 ({dd})", dd, now, n_upd or 0, n_done or 0, n_wip or 0])
            cur.execute("""
                INSERT OR REPLACE INTO snapshot_activities (
                    slot, activity_id, wbs_code, actual_start, actual_finish,
                    forecast_start, forecast_finish, pct_physical, schedule_pct,
                    remaining_d, actual_qty, actual_cost, total_float, free_float, status_code
                )
                SELECT 1, activity_id, wbs_code, actual_start, actual_finish,
                       COALESCE(forecast_start, bl_start), COALESCE(forecast_finish, bl_finish),
                       COALESCE(pct_physical, 0), COALESCE(schedule_pct, 0),
                       COALESCE(remaining_d, original_duration, 0),
                       COALESCE(actual_qty, 0), COALESCE(actual_cost, 0),
                       COALESCE(total_float, 0), COALESCE(free_float, 0),
                       COALESCE(status_code, 'TK_NotStart')
                FROM schedule_activities
            """)
            cur.execute("""
                INSERT INTO settings (key, value) VALUES ('active_slot', '1')
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """)


def _get_snapshots_list(cur):
    """Returns metadata for Slots 1, 2, 3 plus current active_slot."""
    cur.execute("SELECT * FROM schedule_snapshots ORDER BY slot")
    by_slot = {r["slot"]: r for r in dictfetchall(cur)}
    cur.execute("SELECT value FROM settings WHERE key='active_slot'")
    row_as = cur.fetchone()
    active_slot = row_as[0] if row_as else ("1" if 1 in by_slot else "baseline")
    slots = []
    for s in (1, 2, 3):
        info = by_slot.get(s)
        if info:
            slots.append({
                "slot": s,
                "key": f"slot_{s}",
                "name": info["name"],
                "data_date": info["data_date"] or "",
                "source_filename": info["source_filename"] or "",
                "updated_at": info["updated_at"] or "",
                "activities_count": info["activities_count"] or 0,
                "completed_count": info["completed_count"] or 0,
                "in_progress_count": info["in_progress_count"] or 0,
                "populated": True,
            })
        else:
            slots.append({
                "slot": s,
                "key": f"slot_{s}",
                "name": f"Updated Schedule {s} (Empty)",
                "data_date": "",
                "source_filename": "",
                "updated_at": "",
                "activities_count": 0,
                "completed_count": 0,
                "in_progress_count": 0,
                "populated": False,
            })
    return slots, active_slot


def _build_wbs_ancestor_tree(cur, target_codes):
    """
    Given a set/list of structural WBS codes (either short like 'C.TR.TRS.F.PC.A'
    or full like 'PAFBN0327-R.03.C.TR.TRS.F.PC.A'), returns all xer_wbs_full nodes
    needed to construct the exact authentic Primavera P6 multi-level WBS tree up to root.
    """
    if not target_codes:
        return []
    cur.execute("""
        SELECT wbs_id, parent_wbs_id, xer_seq_order, wbs_short_name, wbs_code, wbs_name, wbs_path, depth
        FROM xer_wbs_full
        ORDER BY xer_seq_order
    """)
    all_rows = dictfetchall(cur)
    if not all_rows:
        return []

    by_id = {r["wbs_id"]: r for r in all_rows}
    by_code = {}
    for r in all_rows:
        wc = r["wbs_code"] or ""
        by_code[wc] = r
        # Also index without project prefix (e.g. 'PAFBN0327-R.03.')
        if "." in wc:
            parts = wc.split(".", 1)
            # handle 'PAFBN0327-R.03.C.TR...' where prefix has a dot in 'R.03'
            if wc.startswith("PAFBN0327-R.03."):
                by_code[wc[len("PAFBN0327-R.03."):]] = r
            elif parts[1] not in by_code:
                by_code[parts[1]] = r

    needed_ids = set()
    for code in target_codes:
        node = by_code.get(code)
        if not node and not code.startswith("PAFBN0327-R.03."):
            node = by_code.get("PAFBN0327-R.03." + code)
        guard = 0
        while node and guard < 30:
            guard += 1
            wid = node["wbs_id"]
            if wid in needed_ids:
                break
            needed_ids.add(wid)
            pid = node["parent_wbs_id"]
            node = by_id.get(pid) if pid else None

    result = [r for r in all_rows if r["wbs_id"] in needed_ids]
    result.sort(key=lambda r: (r["xer_seq_order"], r["depth"]))
    return result


def p6_tracker_page(request):
    return render(request, "tracker/p6_tracker.html", {
        "active_app": "tracker",
    })


def dashboard(request):
    return render(request, "timeline_4d/timeline.html", {
        "active_app": "timeline_4d",
    })


def api_p6_bootstrap(request):
    """
    Returns Primavera P6 bootstrap payload ordered by exact P6 XER WBS sequence (`xer_seq_order`),
    including full multi-level P6 WBS ancestor tree (`wbs_tree`), 3-slot schedule snapshots,
    and USD cost / Concrete m3 metrics. Supports optional `?slot=baseline|1|2|3|active`.
    """
    block_filter = request.GET.get("block_villa", "").strip()
    slot_param = (request.GET.get("slot") or "active").strip().lower()
    where_wbs, params_wbs = ["1=1"], []
    if block_filter and block_filter != "ALL":
        where_wbs.append("w.block_villa = %s")
        params_wbs.append(block_filter)

    with connection.cursor() as cur:
        _ensure_snapshot_tables(cur)
        snapshots, active_slot = _get_snapshots_list(cur)

        cur.execute(f"""
            SELECT w.*
            FROM wbs_nodes w
            WHERE {' AND '.join(where_wbs)}
            ORDER BY w.xer_seq_order, w.floor_order, w.bl_start, w.wbs_code
        """, params_wbs)
        wbs_nodes = dictfetchall(cur)

        cur.execute(f"""
            SELECT a.*,
                   COALESCE(w.wbs_name, a.wbs_code) as wbs_name,
                   COALESCE(w.ifc_elements_count, 0) as ifc_elements_count,
                   COALESCE(w.ifc_conc_m3, 0) as wbs_ifc_conc_m3,
                   COALESCE(w.xer_conc_m3, 0) as wbs_xer_conc_m3
            FROM schedule_activities a
            LEFT JOIN wbs_nodes w ON w.wbs_code = a.wbs_code
            WHERE {' AND '.join(where_wbs).replace('w.', 'a.')}
            ORDER BY a.xer_seq_order, a.bl_start, a.activity_id
        """, params_wbs)
        activities = dictfetchall(cur)

        cur.execute("SELECT value FROM settings WHERE key='data_date'")
        dd_row = cur.fetchone()
        data_date = dd_row[0] if dd_row else "2025-11-24"

        # If a specific slot or baseline was requested, overlay it cleanly
        effective_slot = active_slot if slot_param == "active" else slot_param
        if effective_slot == "baseline":
            for a in activities:
                a["actual_start"] = None
                a["actual_finish"] = None
                a["pct_physical"] = 0.0
                a["schedule_pct"] = _compute_schedule_pct(a.get("bl_start"), a.get("bl_finish"), data_date)
                a["remaining_d"] = a.get("original_duration") or 0.0
                a["actual_qty"] = 0.0
                a["remaining_qty"] = a.get("planned_qty") or 0.0
                a["actual_cost"] = 0.0
                a["status_code"] = "TK_NotStart"
        else:
            slot_num = None
            if effective_slot in ("1", "2", "3"):
                slot_num = int(effective_slot)
            elif effective_slot.startswith("slot_"):
                try:
                    slot_num = int(effective_slot.split("_")[1])
                except ValueError:
                    slot_num = None

            if slot_num in (1, 2, 3) and slot_param != "active":
                cur.execute("SELECT data_date FROM schedule_snapshots WHERE slot = %s", [slot_num])
                sr = cur.fetchone()
                if sr and sr[0]:
                    data_date = sr[0]
                cur.execute("SELECT * FROM snapshot_activities WHERE slot = %s", [slot_num])
                snap_map = {r["activity_id"]: r for r in dictfetchall(cur)}
                if snap_map:
                    for a in activities:
                        ov = snap_map.get(a["activity_id"])
                        if ov:
                            a["actual_start"] = ov["actual_start"]
                            a["actual_finish"] = ov["actual_finish"]
                            a["forecast_start"] = ov["forecast_start"]
                            a["forecast_finish"] = ov["forecast_finish"]
                            a["pct_physical"] = ov["pct_physical"] or 0.0
                            a["schedule_pct"] = _compute_schedule_pct(a.get("bl_start"), a.get("bl_finish"), data_date)
                            a["remaining_d"] = ov["remaining_d"]
                            a["actual_qty"] = ov["actual_qty"] or 0.0
                            a["remaining_qty"] = round(max(0.0, float(a.get("planned_qty") or 0) - float(ov["actual_qty"] or 0)), 2)
                            a["actual_cost"] = ov["actual_cost"] or 0.0
                            a["total_float"] = ov["total_float"] if ov["total_float"] is not None else a.get("total_float")
                            a["free_float"] = ov["free_float"] if ov["free_float"] is not None else a.get("free_float")
                            a["status_code"] = ov["status_code"] or "TK_NotStart"
            else:
                # Active live view: compute authentic Schedule % Complete as of current data_date
                for a in activities:
                    a["schedule_pct"] = _compute_schedule_pct(a.get("bl_start"), a.get("bl_finish"), data_date)

        # Build authentic multi-level P6 XER WBS ancestor tree
        wbs_tree = _build_wbs_ancestor_tree(cur, [w["wbs_code"] for w in wbs_nodes])

        cur.execute("SELECT DISTINCT floor, floor_order FROM wbs_nodes WHERE floor != '' ORDER BY floor_order")
        floors = [r[0] for r in cur.fetchall()]

        cur.execute("SELECT COUNT(*) FROM xer_tasks_full")
        full_xer_count = cur.fetchone()[0]

    return JsonResponse({
        "ok": True,
        "data_date": data_date,
        "active_slot": active_slot,
        "effective_slot": effective_slot,
        "snapshots": snapshots,
        "floors": floors,
        "full_xer_count": full_xer_count,
        "wbs_nodes": wbs_nodes,
        "wbs_tree": wbs_tree,
        "activities": activities,
    })


def _compute_full_xer_rollups(cur, data_date):
    """
    Computes authentic FULL-PROJECT bottom-up WBS rollups across ALL 32,373 activities
    in `xer_tasks_full` and ALL 16,832 WBS nodes in `xer_wbs_full` in O(N) time (~0.15s).
    Guarantees WBS & Project Progress % are ALWAYS computed over the entire project,
    never distorted by pagination.
    """
    date_ord_cache = {}
    def to_ord(iso):
        if not iso:
            return None
        s = iso[:10]
        v = date_ord_cache.get(s)
        if v is None:
            try:
                v = datetime.strptime(s, "%Y-%m-%d").toordinal()
            except Exception:
                v = 0
            date_ord_cache[s] = v
        return v or None

    dd_ord = to_ord(data_date) or 0

    cur.execute("""
        SELECT wbs_id, parent_wbs_id, xer_seq_order, wbs_code, wbs_name, wbs_path, depth
        FROM xer_wbs_full
        ORDER BY xer_seq_order
    """)
    wbs_rows = cur.fetchall()
    if not wbs_rows:
        return {}, {}, {}

    # Mutable accumulator per wbs_id
    # [cnt, done_cnt, active_cnt, bl_s, bl_f, act_s, act_f, all_done, cost, acost, pqty, aqty, pct_num, sched_num, wt_sum, tf_min]
    acc = {}
    wbs_meta = {}
    for wid, pid, seq, wc, wn, wp, depth in wbs_rows:
        wbs_meta[wid] = (wid, pid, seq, wc, wn, wp, depth or 0)
        acc[wid] = [0, 0, 0, "9999-12-31", "0000-01-01", "9999-12-31", "0000-01-01", True, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1e9]

    cur.execute("""
        SELECT wbs_id, orig_dur, bl_start, bl_finish, act_start, act_finish,
               pct_phys, total_float, budgeted_cost, planned_qty, actual_qty, status_code
        FROM xer_tasks_full
    """)
    tot_acts = 0
    tot_done = 0
    tot_active = 0
    tot_cost = 0.0
    tot_acost = 0.0
    tot_pct_num = 0.0
    tot_sched_num = 0.0
    tot_wt = 0.0

    for wid, orig_dur, bl_s, bl_f, act_s, act_f, pct, tf, bcost, pqty, aqty, stc in cur.fetchall():
        pct_v = float(pct or 0.0)
        bc_v = float(bcost or 0.0)
        ac_v = round(bc_v * pct_v / 100.0, 2)
        pq_v = float(pqty or 0.0)
        aq_v = float(aqty or 0.0)
        dur_v = float(orig_dur or 0.0)

        # Fast ordinal Schedule % Complete as of data_date
        spct = 0.0
        if bl_s and dd_ord:
            s_o = to_ord(bl_s)
            f_o = to_ord(bl_f or bl_s) or s_o
            if s_o and f_o:
                if f_o <= dd_ord:
                    spct = 100.0
                elif s_o > dd_ord:
                    spct = 0.0
                else:
                    span = max(1, f_o - s_o + 1)
                    spct = min(100.0, max(0.0, ((dd_ord - s_o + 1) / span) * 100.0))

        wt = bc_v if bc_v > 0 else max(1.0, dur_v)
        is_done = (pct_v >= 100.0 or stc == "TK_Complete")
        is_act = (not is_done) and (pct_v > 0.0 or bool(act_s) or stc == "TK_Active")

        tot_acts += 1
        if is_done:
            tot_done += 1
        elif is_act:
            tot_active += 1
        tot_cost += bc_v
        tot_acost += ac_v
        tot_pct_num += pct_v * wt
        tot_sched_num += spct * wt
        tot_wt += wt

        a = acc.get(wid)
        if a is None:
            continue
        a[0] += 1
        if is_done:
            a[1] += 1
        elif is_act:
            a[2] += 1
        if bl_s and bl_s < a[3]:
            a[3] = bl_s
        if bl_f and bl_f > a[4]:
            a[4] = bl_f
        if act_s and act_s < a[5]:
            a[5] = act_s
        if act_f and act_f > a[6]:
            a[6] = act_f
        if not is_done:
            a[7] = False
        a[8] += bc_v
        a[9] += ac_v
        a[10] += pq_v
        a[11] += aq_v
        a[12] += pct_v * wt
        a[13] += spct * wt
        a[14] += wt
        if tf is not None and float(tf) < a[15]:
            a[15] = float(tf)

    # Bottom-up rollup from deepest depth to depth 0
    ordered_by_depth = sorted(wbs_meta.values(), key=lambda x: x[6], reverse=True)
    for wid, pid, seq, wc, wn, wp, depth in ordered_by_depth:
        child = acc[wid]
        if child[0] == 0:
            continue
        parent = acc.get(pid) if pid else None
        if parent is not None:
            parent[0] += child[0]
            parent[1] += child[1]
            parent[2] += child[2]
            if child[3] < parent[3]:
                parent[3] = child[3]
            if child[4] > parent[4]:
                parent[4] = child[4]
            if child[5] < parent[5]:
                parent[5] = child[5]
            if child[6] > parent[6]:
                parent[6] = child[6]
            if not child[7]:
                parent[7] = False
            parent[8] += child[8]
            parent[9] += child[9]
            parent[10] += child[10]
            parent[11] += child[11]
            parent[12] += child[12]
            parent[13] += child[13]
            parent[14] += child[14]
            if child[15] < parent[15]:
                parent[15] = child[15]

    rollups = {}
    for wid, a in acc.items():
        if a[0] == 0:
            continue
        bl_s = a[3] if a[3] < "9999" else ""
        bl_f = a[4] if a[4] > "0000" else ""
        act_s = a[5] if a[5] < "9999" else ""
        act_f = a[6] if (a[7] and a[6] > "0000") else ""
        s_o = to_ord(bl_s)
        f_o = to_ord(bl_f)
        dur = max(1, f_o - s_o) if (s_o and f_o) else 0
        pct_v = round(a[12] / a[14], 2) if a[14] > 0 else 0.0
        spct_v = round(a[13] / a[14], 2) if a[14] > 0 else 0.0
        rem_v = round(dur * (1.0 - pct_v / 100.0)) if dur else 0
        rollups[wid] = {
            "cnt": a[0],
            "done_cnt": a[1],
            "active_cnt": a[2],
            "bl_s": bl_s,
            "bl_f": bl_f,
            "act_s": act_s,
            "act_f": act_f,
            "dur": dur,
            "sched_pct": spct_v,
            "pct": pct_v,
            "rem": rem_v,
            "cost": round(a[8], 2),
            "acost": round(a[9], 2),
            "pqty": round(a[10], 2),
            "aqty": round(a[11], 2),
            "tf": round(a[15]) if a[15] < 1e8 else None,
        }

    project_summary = {
        "total_acts": tot_acts,
        "completed_acts": tot_done,
        "active_acts": tot_active,
        "total_cost": round(tot_cost, 2),
        "actual_cost": round(tot_acost, 2),
        "sched_pct": round(tot_sched_num / tot_wt, 2) if tot_wt > 0 else 0.0,
        "perf_pct": round(tot_pct_num / tot_wt, 2) if tot_wt > 0 else 0.0,
        "data_date": data_date,
    }
    return rollups, project_summary, wbs_meta


def api_p6_full_xer(request):
    """
    Full P6 XER Activity List supporting BOTH:
      - `mode=full`: returns ALL matching activities (up to 32,373) in compact arrays for 60fps virtual scroll
      - `mode=paged`: server-side pagination (`limit`, `offset`)
    In BOTH modes, WBS & Project Progress % (`wbs_rollups` & `project_summary`) are ALWAYS calculated
    across the FULL 32,373-activity project — never just the visible page!
    """
    q = (request.GET.get("search") or "").strip()
    status = (request.GET.get("status") or "ALL").strip().upper()
    slot_param = (request.GET.get("slot") or "active").strip().lower()
    sort_col = (request.GET.get("sort_col") or "xer_seq_order").strip()
    sort_dir = "DESC" if (request.GET.get("sort_dir") or "asc").lower() == "desc" else "ASC"
    req_mode = (request.GET.get("mode") or "").strip().lower()
    if req_mode in ("full", "paged"):
        mode = req_mode
    else:
        mode = "paged" if "limit" in request.GET else "full"
    limit = min(int(request.GET.get("limit", 300)), 2000)
    offset = max(0, int(request.GET.get("offset", 0)))

    allowed_sort = {
        "xer_seq_order": "xer_seq_order",
        "wbs_code": "wbs_code",
        "activity_id": "task_code",
        "activity_name": "task_name",
        "original_duration": "orig_dur",
        "remaining_d": "rem_dur",
        "bl_start": "bl_start",
        "bl_finish": "bl_finish",
        "actual_start": "act_start",
        "actual_finish": "act_finish",
        "pct_physical": "pct_phys",
        "total_float": "total_float",
        "budgeted_cost": "budgeted_cost",
        "planned_qty": "planned_qty",
        "actual_qty": "actual_qty",
    }
    order_col = allowed_sort.get(sort_col, "xer_seq_order")

    where, params = ["1=1"], []
    if q:
        where.append("(task_code LIKE %s OR task_name LIKE %s OR wbs_code LIKE %s OR wbs_name LIKE %s OR wbs_path LIKE %s)")
        params += [f"%{q}%"] * 5
    if status == "ACTIVE":
        where.append("pct_phys > 0 AND pct_phys < 100")
    elif status == "DONE":
        where.append("pct_phys >= 100")
    elif status == "OPEN":
        where.append("pct_phys <= 0")
    elif status == "CRIT":
        where.append("is_crit = 1")

    base_sql = f"FROM xer_tasks_full WHERE {' AND '.join(where)}"
    with connection.cursor() as cur:
        _ensure_snapshot_tables(cur)
        cur.execute("SELECT value FROM settings WHERE key='data_date'")
        dd_row = cur.fetchone()
        data_date = dd_row[0] if dd_row else "2025-11-24"

        snap_map = {}
        if slot_param in ("1", "2", "3", "slot_1", "slot_2", "slot_3"):
            s_num = int(slot_param.replace("slot_", ""))
            cur.execute("SELECT data_date FROM schedule_snapshots WHERE slot = %s", [s_num])
            sr = cur.fetchone()
            if sr and sr[0]:
                data_date = sr[0]
            cur.execute("SELECT activity_id, actual_start, actual_finish, pct_physical, remaining_d, actual_qty, status_code FROM snapshot_activities WHERE slot = %s", [s_num])
            snap_map = {r[0]: r for r in cur.fetchall()}

        # ALWAYS compute full-project rollups across ALL 32,373 activities!
        all_rollups, project_summary, wbs_meta = _compute_full_xer_rollups(cur, data_date)

        cur.execute(f"SELECT COUNT(*) {base_sql}", params)
        total = cur.fetchone()[0]

        date_ord_cache = {}
        def fast_sched_pct(bl_s, bl_f):
            if not bl_s or not data_date:
                return 0.0
            bf = bl_f or bl_s
            if bf <= data_date:
                return 100.0
            if bl_s > data_date:
                return 0.0
            if bl_s not in date_ord_cache:
                try:
                    date_ord_cache[bl_s] = datetime.strptime(bl_s[:10], "%Y-%m-%d").toordinal()
                except Exception:
                    date_ord_cache[bl_s] = 0
            if bf not in date_ord_cache:
                try:
                    date_ord_cache[bf] = datetime.strptime(bf[:10], "%Y-%m-%d").toordinal()
                except Exception:
                    date_ord_cache[bf] = 0
            if data_date not in date_ord_cache:
                try:
                    date_ord_cache[data_date] = datetime.strptime(data_date[:10], "%Y-%m-%d").toordinal()
                except Exception:
                    date_ord_cache[data_date] = 0
            s_o, f_o, d_o = date_ord_cache[bl_s], date_ord_cache[bf], date_ord_cache[data_date]
            if not s_o or not f_o or not d_o:
                return 0.0
            return round(min(100.0, max(0.0, ((d_o - s_o + 1) / max(1, f_o - s_o + 1)) * 100.0)), 2)

        if mode == "full":
            cur.execute(f"""
                SELECT task_code, task_name, wbs_id, wbs_code, xer_seq_order,
                       orig_dur, rem_dur, bl_start, bl_finish, act_start, act_finish,
                       pct_phys, total_float, is_crit, status_code,
                       budgeted_cost, planned_qty, actual_qty, qty_unit, in_bim_scope
                {base_sql}
                ORDER BY {order_col} {sort_dir}, xer_seq_order ASC, bl_start ASC, task_code ASC
            """, params)
            raw_rows = cur.fetchall()

            rows_compact = []
            used_wids = set()
            for r in raw_rows:
                (tc, tn, wid, wc, seq, od, rd, bs, bf, as_, af_, pct, tf, crit, stc, bc, pq, aq, unit, bim) = r
                if slot_param == "baseline":
                    as_, af_, pct, rd, aq, stc = None, None, 0.0, (od or 0.0), 0.0, "TK_NotStart"
                elif tc in snap_map:
                    ov = snap_map[tc]
                    as_, af_, pct = ov[1], ov[2], (ov[3] or 0.0)
                    rd = ov[4] if ov[4] is not None else rd
                    aq = ov[5] or 0.0
                    stc = ov[6] or "TK_NotStart"
                used_wids.add(wid)
                spct = fast_sched_pct(bs, bf)
                acost = round(float(bc or 0.0) * float(pct or 0.0) / 100.0, 2)
                rqty = round(max(0.0, float(pq or 0.0) - float(aq or 0.0)), 2)
                rows_compact.append([
                    tc, tn, wid, wc, seq,
                    od or 0, rd or 0, bs or "", bf or "", as_ or "", af_ or "",
                    pct or 0, spct, tf or 0, crit or 0, stc or "TK_NotStart",
                    bc or 0, acost, pq or 0, aq or 0, rqty, unit or "", bim or 0
                ])

            # Collect needed WBS ancestor chain
            needed_wids = set()
            for wid in used_wids:
                cur_wid = wid
                guard = 0
                while cur_wid and cur_wid in wbs_meta and cur_wid not in needed_wids and guard < 30:
                    guard += 1
                    needed_wids.add(cur_wid)
                    cur_wid = wbs_meta[cur_wid][1]

            wbs_compact = []
            wbs_rollups_out = {}
            for wid in needed_wids:
                _, pid, seq, wc, wn, wp, depth = wbs_meta[wid]
                wbs_compact.append([wid, pid or "", seq, wc or "", wn or "", wp or "", depth])
                if wid in all_rollups:
                    wbs_rollups_out[wid] = all_rollups[wid]
            wbs_compact.sort(key=lambda x: (x[2], x[6]))

            payload = {
                "ok": True,
                "mode": "full",
                "total": total,
                "data_date": data_date,
                "project_summary": project_summary,
                "cols": [
                    "activity_id", "activity_name", "wbs_id", "wbs_code", "xer_seq_order",
                    "original_duration", "remaining_d", "bl_start", "bl_finish", "actual_start", "actual_finish",
                    "pct_physical", "schedule_pct", "total_float", "is_critical", "status_code",
                    "budgeted_cost", "actual_cost", "planned_qty", "actual_qty", "remaining_qty", "qty_unit", "in_bim_scope"
                ],
                "rows_compact": rows_compact,
                "wbs_cols": ["wbs_id", "parent_wbs_id", "xer_seq_order", "wbs_code", "wbs_name", "wbs_path", "depth"],
                "wbs_compact": wbs_compact,
                "wbs_rollups": wbs_rollups_out,
            }
            raw_json = json.dumps(payload, separators=(",", ":")).encode("utf-8")
            if "gzip" in (request.META.get("HTTP_ACCEPT_ENCODING") or "").lower():
                resp = HttpResponse(gzip.compress(raw_json, compresslevel=6), content_type="application/json")
                resp["Content-Encoding"] = "gzip"
                resp["Vary"] = "Accept-Encoding"
                return resp
            return HttpResponse(raw_json, content_type="application/json")

        # Paginated mode (`mode == "paged"`): return page slice + FULL-PROJECT rollups for every WBS band!
        cur.execute(f"""
            SELECT task_code as activity_id,
                   task_name as activity_name,
                   wbs_id, wbs_code, wbs_name, wbs_path, xer_seq_order,
                   orig_dur as original_duration,
                   rem_dur as remaining_d,
                   bl_start, bl_finish,
                   act_start as actual_start,
                   act_finish as actual_finish,
                   pct_phys as pct_physical,
                   total_float,
                   is_crit as is_critical,
                   status_code,
                   budgeted_cost,
                   ROUND(budgeted_cost * pct_phys / 100.0, 2) as actual_cost,
                   planned_qty, actual_qty,
                   ROUND(MAX(0, planned_qty - actual_qty), 2) as remaining_qty,
                   qty_unit,
                   in_bim_scope
            {base_sql}
            ORDER BY {order_col} {sort_dir}, xer_seq_order ASC, bl_start ASC, task_code ASC
            LIMIT %s OFFSET %s
        """, params + [limit, offset])
        rows = dictfetchall(cur)
        needed_wids = set()
        for r in rows:
            r["schedule_pct"] = fast_sched_pct(r.get("bl_start"), r.get("bl_finish"))
            cur_wid = r.get("wbs_id")
            guard = 0
            while cur_wid and cur_wid in wbs_meta and cur_wid not in needed_wids and guard < 30:
                guard += 1
                needed_wids.add(cur_wid)
                cur_wid = wbs_meta[cur_wid][1]

        wbs_tree = []
        wbs_rollups_out = {}
        for wid in needed_wids:
            _, pid, seq, wc, wn, wp, depth = wbs_meta[wid]
            wbs_tree.append({
                "wbs_id": wid, "parent_wbs_id": pid or "", "xer_seq_order": seq,
                "wbs_code": wc or "", "wbs_name": wn or "", "wbs_path": wp or "", "depth": depth
            })
            if wid in all_rollups:
                wbs_rollups_out[wid] = all_rollups[wid]
        wbs_tree.sort(key=lambda x: (x["xer_seq_order"], x["depth"]))

    return JsonResponse({
        "ok": True,
        "mode": "paged",
        "total": total,
        "offset": offset,
        "limit": limit,
        "data_date": data_date,
        "project_summary": project_summary,
        "wbs_tree": wbs_tree,
        "wbs_rollups": wbs_rollups_out,
        "rows": rows,
    })


def api_schedules(request):
    """Returns Baseline R.03 + the 3 stored Updated Schedule slots (name, Data Date, counts)."""
    with connection.cursor() as cur:
        _ensure_snapshot_tables(cur)
        snapshots, active_slot = _get_snapshots_list(cur)
        cur.execute("SELECT value FROM settings WHERE key='data_date'")
        dd_row = cur.fetchone()
        data_date = dd_row[0] if dd_row else "2025-11-24"
    return JsonResponse({
        "ok": True,
        "data_date": data_date,
        "active_slot": active_slot,
        "snapshots": snapshots,
    })


@csrf_exempt
def api_schedules_activate(request):
    """Loads one of the 3 stored Updated Schedule slots (or baseline) into the active live tables."""
    if request.method != "POST":
        return JsonResponse({"ok": False, "error": "POST required"}, status=405)
    body = json.loads(request.body.decode("utf-8") or "{}")
    slot_raw = str(body.get("slot") or "1").strip().lower()
    now = datetime.now().isoformat(timespec="seconds")

    with connection.cursor() as cur:
        _ensure_snapshot_tables(cur)
        if slot_raw == "baseline":
            cur.execute("""
                UPDATE schedule_activities
                SET actual_start = NULL, actual_finish = NULL,
                    forecast_start = bl_start, forecast_finish = bl_finish,
                    pct_physical = 0, schedule_pct = 0,
                    remaining_d = original_duration,
                    actual_qty = 0, remaining_qty = planned_qty,
                    actual_cost = 0, status_code = 'TK_NotStart',
                    updated_at = %s, updated_by = 'baseline_reset'
            """, [now])
            cur.execute("""
                INSERT INTO settings (key, value) VALUES ('active_slot', 'baseline')
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """)
            snapshots, active_slot = _get_snapshots_list(cur)
            return JsonResponse({"ok": True, "active_slot": active_slot, "snapshots": snapshots})

        slot_num = int(slot_raw.replace("slot_", ""))
        cur.execute("SELECT name, data_date FROM schedule_snapshots WHERE slot = %s", [slot_num])
        meta = cur.fetchone()
        if not meta:
            return JsonResponse({"ok": False, "error": f"Updated Schedule {slot_num} is empty"}, status=404)

        snap_name, snap_dd = meta
        cur.execute("SELECT * FROM snapshot_activities WHERE slot = %s", [slot_num])
        snap_rows = dictfetchall(cur)
        for ov in snap_rows:
            cur.execute("""
                UPDATE schedule_activities
                SET actual_start = %s, actual_finish = %s,
                    forecast_start = %s, forecast_finish = %s,
                    pct_physical = %s, schedule_pct = %s,
                    remaining_d = %s, actual_qty = %s,
                    remaining_qty = MAX(0, ROUND(COALESCE(planned_qty,0) - %s, 2)),
                    actual_cost = %s, total_float = %s, free_float = %s,
                    status_code = %s, updated_at = %s, updated_by = %s
                WHERE activity_id = %s
            """, [
                ov["actual_start"], ov["actual_finish"],
                ov["forecast_start"], ov["forecast_finish"],
                ov["pct_physical"], ov["schedule_pct"],
                ov["remaining_d"], ov["actual_qty"], ov["actual_qty"],
                ov["actual_cost"], ov["total_float"], ov["free_float"],
                ov["status_code"], now, f"slot_{slot_num}", ov["activity_id"]
            ])
        if snap_dd:
            cur.execute("""
                INSERT INTO settings (key, value) VALUES ('data_date', %s)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """, [snap_dd])
        cur.execute("""
            INSERT INTO settings (key, value) VALUES ('active_slot', %s)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
        """, [str(slot_num)])
        snapshots, active_slot = _get_snapshots_list(cur)

    return JsonResponse({
        "ok": True,
        "active_slot": active_slot,
        "name": snap_name,
        "data_date": snap_dd,
        "updated_activities": len(snap_rows),
        "snapshots": snapshots,
    })


def api_4d_actuals(request):
    """
    Lightweight live snapshot of all schedule_activities actuals + forecast dates + WBS concrete/cost
    metrics for 4D Timeline & Dual-Camera Split Compare. Supports `?slot=active|baseline|1|2|3`.
    """
    slot_param = (request.GET.get("slot") or "active").strip().lower()
    with connection.cursor() as cur:
        _ensure_snapshot_tables(cur)
        snapshots, active_slot = _get_snapshots_list(cur)
        cur.execute("SELECT value FROM settings WHERE key='data_date'")
        dd_row = cur.fetchone()
        data_date = dd_row[0] if dd_row else "2025-11-24"

        cur.execute("""
            SELECT wbs_code, COALESCE(ifc_conc_m3, 0), COALESCE(xer_conc_m3, 0), COALESCE(budgeted_cost, 0)
            FROM wbs_nodes
        """)
        wbs_metrics = {
            wc: {"ifc_m3": round(float(im), 2), "xer_m3": round(float(xm), 2), "cost": round(float(bc), 2)}
            for wc, im, xm, bc in cur.fetchall()
        }

        cur.execute("""
            SELECT activity_id, wbs_code, bl_start, bl_finish,
                   actual_start, actual_finish, forecast_start, forecast_finish,
                   pct_physical, schedule_pct, remaining_d, planned_qty, actual_qty, qty_unit,
                   budgeted_cost, actual_cost, status_code
            FROM schedule_activities
        """)
        acts = {}
        for (aid, wbs, bl_s, bl_f, act_s, act_f, fc_s, fc_f, pct, spct, rem, pqty, aqty, unit, bcost, acost, stc) in cur.fetchall():
            acts[aid] = {
                "wbs": wbs,
                "bl_s": bl_s,
                "bl_f": bl_f,
                "act_s": act_s,
                "act_f": act_f,
                "fc_s": fc_s or bl_s,
                "fc_f": fc_f or bl_f,
                "pct": float(pct or 0.0),
                "sched_pct": float(spct or 0.0),
                "rem": rem,
                "pqty": float(pqty or 0.0),
                "aqty": float(aqty or 0.0),
                "unit": unit or "m3",
                "cost": float(bcost or 0.0),
                "acost": float(acost or 0.0),
                "status": stc or "TK_NotStart",
            }

        slot_name = "Live Actuals"
        if slot_param == "baseline":
            slot_name = "Baseline R.03"
            for a in acts.values():
                a["act_s"] = None
                a["act_f"] = None
                a["fc_s"] = a["bl_s"]
                a["fc_f"] = a["bl_f"]
                a["pct"] = 0.0
                a["aqty"] = 0.0
                a["acost"] = 0.0
                a["status"] = "TK_NotStart"
        else:
            slot_num = None
            if slot_param in ("1", "2", "3"):
                slot_num = int(slot_param)
            elif slot_param.startswith("slot_"):
                try:
                    slot_num = int(slot_param.split("_")[1])
                except ValueError:
                    slot_num = None
            elif slot_param == "active" and active_slot in ("1", "2", "3"):
                slot_num = int(active_slot)

            if slot_num in (1, 2, 3):
                cur.execute("SELECT name, data_date FROM schedule_snapshots WHERE slot = %s", [slot_num])
                srow = cur.fetchone()
                if srow:
                    slot_name = srow[0]
                    if srow[1]:
                        data_date = srow[1]
                    if slot_param != "active":
                        cur.execute("SELECT * FROM snapshot_activities WHERE slot = %s", [slot_num])
                        snap_map = {r["activity_id"]: r for r in dictfetchall(cur)}
                        for aid, a in acts.items():
                            ov = snap_map.get(aid)
                            if ov:
                                a["act_s"] = ov["actual_start"]
                                a["act_f"] = ov["actual_finish"]
                                a["fc_s"] = ov["forecast_start"] or a["bl_s"]
                                a["fc_f"] = ov["forecast_finish"] or a["bl_f"]
                                a["pct"] = float(ov["pct_physical"] or 0.0)
                                a["sched_pct"] = float(ov["schedule_pct"] or 0.0)
                                a["rem"] = ov["remaining_d"]
                                a["aqty"] = float(ov["actual_qty"] or 0.0)
                                a["acost"] = float(ov["actual_cost"] or 0.0)
                                a["status"] = ov["status_code"] or "TK_NotStart"
                else:
                    slot_name = f"Updated Schedule {slot_num} (Empty)"
                    if slot_param != "active":
                        for a in acts.values():
                            a["act_s"] = None
                            a["act_f"] = None
                            a["pct"] = 0.0
                            a["aqty"] = 0.0
                            a["acost"] = 0.0
                            a["status"] = "TK_NotStart"

    return JsonResponse({
        "ok": True,
        "data_date": data_date,
        "active_slot": active_slot,
        "slot": slot_param,
        "slot_name": slot_name,
        "snapshots": snapshots,
        "wbs_metrics": wbs_metrics,
        "acts": acts,
    })


def api_wbs_info(request):
    """
    Returns clean WBS metadata (WBS ID, WBS Name, WBS Path, Concrete m3, Cost) + linked activities
    for 3D Viewer, supporting `?slot=active|baseline|1|2|3` so the Viewer reads live P6 Activity progress
    directly from any stored Updated P6 XER file!
    """
    wbs_code = (request.GET.get("wbs_code") or "").strip()
    slot_param = (request.GET.get("slot") or "active").strip().lower()
    if not wbs_code:
        return JsonResponse({"ok": False, "error": "wbs_code required"}, status=400)

    with connection.cursor() as cur:
        _ensure_snapshot_tables(cur)
        snapshots, active_slot = _get_snapshots_list(cur)
        cur.execute("SELECT value FROM settings WHERE key='data_date'")
        dd_row = cur.fetchone()
        data_date = dd_row[0] if dd_row else "2025-11-24"

        cur.execute("""
            SELECT wbs_code, wbs_name, wbs_path, block_villa, floor, structural_element,
                   ifc_elements_count, ifc_conc_m3, xer_conc_m3, budgeted_cost
            FROM wbs_nodes
            WHERE wbs_code = %s
        """, [wbs_code])
        rows = dictfetchall(cur)
        wbs_meta = rows[0] if rows else None

        if not wbs_meta:
            cur.execute("""
                SELECT wbs_code, wbs_name, wbs_path
                FROM xer_wbs_full
                WHERE wbs_code LIKE %s OR wbs_short_name = %s
                LIMIT 1
            """, [f"%{wbs_code}", wbs_code])
            xr = dictfetchall(cur)
            if xr:
                wbs_meta = xr[0]

        cur.execute("""
            SELECT activity_id, activity_name, stage_code, stage_label,
                   bl_start, bl_finish, original_duration,
                   actual_start, actual_finish, forecast_start, forecast_finish,
                   pct_physical, schedule_pct, remaining_d, status_code,
                   planned_qty, actual_qty, remaining_qty, qty_unit,
                   budgeted_cost, actual_cost
            FROM schedule_activities
            WHERE wbs_code = %s
            ORDER BY xer_seq_order, bl_start, activity_id
        """, [wbs_code])
        activities = dictfetchall(cur)

        slot_name = "Live Active Schedule"
        effective_slot = active_slot if slot_param == "active" else slot_param
        if effective_slot == "baseline":
            slot_name = "Baseline R.03"
            for a in activities:
                a["actual_start"] = None
                a["actual_finish"] = None
                a["pct_physical"] = 0.0
                a["schedule_pct"] = _compute_schedule_pct(a.get("bl_start"), a.get("bl_finish"), data_date)
                a["remaining_d"] = a.get("original_duration") or 0.0
                a["actual_qty"] = 0.0
                a["actual_cost"] = 0.0
                a["status_code"] = "TK_NotStart"
        else:
            slot_num = None
            if effective_slot in ("1", "2", "3"):
                slot_num = int(effective_slot)
            elif effective_slot.startswith("slot_"):
                try:
                    slot_num = int(effective_slot.split("_")[1])
                except ValueError:
                    slot_num = None
            if slot_num in (1, 2, 3):
                cur.execute("SELECT name, data_date FROM schedule_snapshots WHERE slot = %s", [slot_num])
                srow = cur.fetchone()
                if srow:
                    slot_name = srow[0]
                    if srow[1]:
                        data_date = srow[1]
                    if slot_param != "active":
                        cur.execute("SELECT * FROM snapshot_activities WHERE slot = %s AND wbs_code = %s", [slot_num, wbs_code])
                        snap_map = {r["activity_id"]: r for r in dictfetchall(cur)}
                        for a in activities:
                            ov = snap_map.get(a["activity_id"])
                            if ov:
                                a["actual_start"] = ov["actual_start"]
                                a["actual_finish"] = ov["actual_finish"]
                                a["forecast_start"] = ov["forecast_start"] or a["bl_start"]
                                a["forecast_finish"] = ov["forecast_finish"] or a["bl_finish"]
                                a["pct_physical"] = round(float(ov["pct_physical"] or 0.0), 2)
                                a["remaining_d"] = ov["remaining_d"]
                                a["actual_qty"] = ov["actual_qty"] or 0.0
                                a["actual_cost"] = ov["actual_cost"] or 0.0
                                a["status_code"] = ov["status_code"] or "TK_NotStart"
            for a in activities:
                a["pct_physical"] = round(float(a.get("pct_physical") or 0.0), 2)
                a["schedule_pct"] = _compute_schedule_pct(a.get("bl_start"), a.get("bl_finish"), data_date)

    return JsonResponse({
        "ok": True,
        "wbs": wbs_meta or {"wbs_code": wbs_code, "wbs_name": wbs_code, "wbs_path": wbs_code},
        "data_date": data_date,
        "active_slot": active_slot,
        "slot_name": slot_name,
        "snapshots": snapshots,
        "activities": activities,
    })


def api_p6_activity_details(request):
    """Returns Predecessors, Successors, and Resource assignments for a selected activity_id."""
    aid = request.GET.get("activity_id", "").strip()
    if not aid:
        return JsonResponse({"ok": False, "error": "activity_id required"}, status=400)

    with connection.cursor() as cur:
        cur.execute("""
            SELECT id, pred_activity_id, pred_activity_name, succ_activity_id, succ_activity_name,
                   rel_type, lag_days, is_critical, is_driving,
                   pred_start, pred_finish, succ_start, succ_finish
            FROM activity_relationships
            WHERE succ_activity_id = %s
            ORDER BY id
        """, [aid])
        predecessors = dictfetchall(cur)

        cur.execute("""
            SELECT id, pred_activity_id, pred_activity_name, succ_activity_id, succ_activity_name,
                   rel_type, lag_days, is_critical, is_driving,
                   pred_start, pred_finish, succ_start, succ_finish
            FROM activity_relationships
            WHERE pred_activity_id = %s
            ORDER BY id
        """, [aid])
        successors = dictfetchall(cur)

        cur.execute("""
            SELECT id, activity_id, rsrc_short_name, rsrc_name, rsrc_id_name, rsrc_type,
                   unit_abbrev, price_per_unit, rate_type, rate_source, is_primary,
                   budgeted_units, actual_units, remaining_units, remaining_per_time,
                   role_name, cost_account
            FROM activity_resources
            WHERE activity_id = %s
            ORDER BY id
        """, [aid])
        resources = dictfetchall(cur)

    return JsonResponse({
        "ok": True,
        "activity_id": aid,
        "predecessors": predecessors,
        "successors": successors,
        "resources": resources,
    })


def _apply_activity_progress(cur, target_aid, body, now, by):
    """Shared helper to update schedule_activities + activity_resources + progress + xer_tasks_full."""
    cur.execute("SELECT * FROM schedule_activities WHERE activity_id = %s", [target_aid])
    rows = dictfetchall(cur)
    if not rows:
        return None, 0
    cur_act = rows[0]

    orig_dur = float(body["original_duration"]) if body.get("original_duration") not in [None, ""] else float(cur_act.get("original_duration") or 0)
    p_qty = float(body["planned_qty"]) if body.get("planned_qty") not in [None, ""] else float(cur_act.get("planned_qty") or 0)
    b_cost = float(body["budgeted_cost"]) if body.get("budgeted_cost") not in [None, ""] else float(cur_act.get("budgeted_cost") or 0)

    has_aqty = "actual_qty" in body and body["actual_qty"] not in [None, ""]
    has_pct = "pct_physical" in body and body["pct_physical"] not in [None, ""]

    if has_aqty and not has_pct and p_qty > 0:
        a_qty = max(0.0, float(body["actual_qty"]))
        pct = max(0.0, min(100.0, round((a_qty / p_qty) * 100.0, 1)))
    elif has_pct and not has_aqty:
        pct = max(0.0, min(100.0, float(body["pct_physical"])))
        a_qty = round(p_qty * (pct / 100.0), 2) if p_qty > 0 else float(cur_act.get("actual_qty") or 0)
    elif has_aqty and has_pct:
        a_qty = max(0.0, float(body["actual_qty"]))
        pct = max(0.0, min(100.0, float(body["pct_physical"])))
    else:
        pct = float(cur_act.get("pct_physical") or 0)
        a_qty = float(cur_act.get("actual_qty") or 0)

    rem_qty = float(body["remaining_qty"]) if body.get("remaining_qty") not in [None, ""] else round(max(0.0, p_qty - a_qty), 2)
    a_cost = float(body["actual_cost"]) if body.get("actual_cost") not in [None, ""] else round(b_cost * (pct / 100.0), 2)
    sched_pct = float(body["schedule_pct"]) if body.get("schedule_pct") not in [None, ""] else pct

    if body.get("remaining_d") not in [None, ""]:
        rem_d = max(0.0, float(body["remaining_d"]))
    elif has_pct or has_aqty:
        rem_d = round(max(0.0, orig_dur * (1.0 - pct / 100.0)), 1)
    else:
        rem_d = float(cur_act["remaining_d"] if cur_act["remaining_d"] is not None else orig_dur)

    act_s = _fmt_iso(body["actual_start"]) if "actual_start" in body else cur_act["actual_start"]
    act_f = _fmt_iso(body["actual_finish"]) if "actual_finish" in body else cur_act["actual_finish"]

    status_code = "TK_Complete" if (pct >= 100 or act_f) else ("TK_Active" if (pct > 0 or act_s or a_qty > 0) else "TK_NotStart")
    b_lbr = float(body["budgeted_labor_units"]) if body.get("budgeted_labor_units") not in [None, ""] else float(cur_act.get("budgeted_labor_units") or 0)
    a_lbr = float(body["actual_labor_units"]) if body.get("actual_labor_units") not in [None, ""] else float(cur_act.get("actual_labor_units") or 0)
    r_lbr = float(body["remaining_labor_units"]) if body.get("remaining_labor_units") not in [None, ""] else max(0.0, b_lbr - a_lbr)
    ac_lbr = round(a_lbr + r_lbr, 2)

    cur.execute("""
        UPDATE schedule_activities
        SET activity_name = %s,
            original_duration = %s,
            bl_start = %s,
            bl_finish = %s,
            actual_start = %s,
            actual_finish = %s,
            pct_physical = %s,
            schedule_pct = %s,
            remaining_d = %s,
            planned_qty = %s,
            actual_qty = %s,
            remaining_qty = %s,
            qty_unit = %s,
            budgeted_cost = %s,
            actual_cost = %s,
            total_float = %s,
            free_float = %s,
            activity_type = %s,
            duration_type = %s,
            complete_pct_type = %s,
            calendar_name = %s,
            responsible_manager = %s,
            primary_resource = %s,
            status_code = %s,
            cstr_type = %s,
            cstr_date = %s,
            cstr_type2 = %s,
            cstr_date2 = %s,
            expect_end_date = %s,
            suspend_date = %s,
            resume_date = %s,
            budgeted_labor_units = %s,
            actual_labor_units = %s,
            remaining_labor_units = %s,
            at_complete_labor_units = %s,
            updated_at = %s,
            updated_by = %s
        WHERE activity_id = %s
    """, [
        body.get("activity_name", cur_act["activity_name"]),
        orig_dur,
        body.get("bl_start", cur_act["bl_start"]),
        body.get("bl_finish", cur_act["bl_finish"]),
        act_s,
        act_f,
        round(pct, 2),
        round(sched_pct, 2),
        round(rem_d, 1),
        round(p_qty, 2),
        round(a_qty, 2),
        round(rem_qty, 2),
        body.get("qty_unit", cur_act.get("qty_unit") or "m3"),
        round(b_cost, 2),
        round(a_cost, 2),
        float(body["total_float"]) if body.get("total_float") not in [None, ""] else float(cur_act.get("total_float") or 0),
        float(body["free_float"]) if body.get("free_float") not in [None, ""] else float(cur_act.get("free_float") or 0),
        body.get("activity_type", cur_act.get("activity_type") or "Task Dependent"),
        body.get("duration_type", cur_act.get("duration_type") or "Fixed Duration & Units"),
        body.get("complete_pct_type", cur_act.get("complete_pct_type") or "Physical"),
        body.get("calendar_name", cur_act.get("calendar_name") or "Afrexim - 6 Days 01"),
        body.get("responsible_manager", cur_act.get("responsible_manager") or "T-Afrexim Bank"),
        body.get("primary_resource", cur_act.get("primary_resource") or ""),
        status_code,
        body.get("cstr_type", cur_act.get("cstr_type") or "< None >"),
        _fmt_iso(body.get("cstr_date", cur_act.get("cstr_date"))),
        body.get("cstr_type2", cur_act.get("cstr_type2") or "< None >"),
        _fmt_iso(body.get("cstr_date2", cur_act.get("cstr_date2"))),
        _fmt_iso(body.get("expect_end_date", cur_act.get("expect_end_date"))),
        _fmt_iso(body.get("suspend_date", cur_act.get("suspend_date"))),
        _fmt_iso(body.get("resume_date", cur_act.get("resume_date"))),
        round(b_lbr, 2),
        round(a_lbr, 2),
        round(r_lbr, 2),
        ac_lbr,
        now,
        by,
        target_aid,
    ])

    # Sync primary material resource row in activity_resources
    if has_aqty or has_pct:
        cur.execute("""
            UPDATE activity_resources
            SET actual_units = CASE WHEN UPPER(unit_abbrev) != '' THEN %s ELSE ROUND(budgeted_units * %s / 100.0, 2) END,
                remaining_units = CASE WHEN UPPER(unit_abbrev) != '' THEN MAX(0, ROUND(budgeted_units - %s, 2)) ELSE MAX(0, ROUND(budgeted_units * (1.0 - %s / 100.0), 2)) END
            WHERE activity_id = %s
        """, [round(a_qty, 2), round(pct, 1), round(a_qty, 2), round(pct, 1), target_aid])

    # Sync Full XER mirror row if present
    cur.execute("""
        UPDATE xer_tasks_full
        SET act_start = %s, act_finish = %s, pct_phys = %s, rem_dur = %s, actual_qty = %s, status_code = %s
        WHERE task_code = %s
    """, [act_s, act_f, round(pct, 1), round(rem_d, 1), round(a_qty, 2), status_code, target_aid])

    # Sync linked BIM element-stages in `progress`
    cur.execute("SELECT id, globalid, qty FROM elements WHERE activity_id = %s", [target_aid])
    el_rows = cur.fetchall()
    for eid, guid, qty in el_rows:
        cur.execute("""
            INSERT INTO progress (
                element_id, globalid, activity_id, actual_start, actual_finish,
                pct_physical, remaining_d, qty_actual, updated_at, updated_by
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT(element_id) DO UPDATE SET
                actual_start = excluded.actual_start,
                actual_finish = excluded.actual_finish,
                pct_physical = excluded.pct_physical,
                remaining_d = excluded.remaining_d,
                qty_actual = excluded.qty_actual,
                updated_at = excluded.updated_at,
                updated_by = excluded.updated_by
        """, [
            eid, guid, target_aid, act_s, act_f,
            round(pct, 1), round(rem_d, 1),
            round(float(qty or 1.0) * (pct / 100.0), 2),
            now, by
        ])

    cur.execute("SELECT * FROM schedule_activities WHERE activity_id = %s", [target_aid])
    return dictfetchall(cur)[0], len(el_rows)


@csrf_exempt
def api_p6_activity_update(request):
    if request.method != "POST":
        return JsonResponse({"ok": False, "error": "POST required"}, status=405)

    body = json.loads(request.body.decode("utf-8") or "{}")
    aid = (body.get("activity_id") or "").strip()
    wbs_code = (body.get("wbs_code") or "").strip()
    if not aid and not wbs_code:
        return JsonResponse({"ok": False, "error": "activity_id or wbs_code required"}, status=400)

    now = datetime.now().isoformat(timespec="seconds")
    by = body.get("updated_by") or "p6_tracker"

    with connection.cursor() as cur:
        target_aids = [aid] if aid else []
        if not target_aids and wbs_code:
            cur.execute("SELECT activity_id FROM schedule_activities WHERE wbs_code = %s", [wbs_code])
            target_aids = [r[0] for r in cur.fetchall()]

        if not target_aids:
            return JsonResponse({"ok": False, "error": "No matching activity found"}, status=404)

        updated_acts = []
        total_el_updated = 0
        for target_aid in target_aids:
            act_obj, n_el = _apply_activity_progress(cur, target_aid, body, now, by)
            if act_obj:
                updated_acts.append(act_obj)
                total_el_updated += n_el

    return JsonResponse({
        "ok": True,
        "updated_activities": updated_acts,
        "updated_elements": total_el_updated,
    })


def api_progress_export_excel(request):
    """
    Exports a styled Excel (.xlsx) workbook at any paused 4D date or P6 Data Date:
      - Sheet 1: `Activity_Progress` (Read-only reference columns in grey + Editable yellow columns
                 for Actual Start, Actual Finish, Actual Qty, Physical % Complete, Remaining Duration, Remarks)
      - Sheet 2: `Floor_Concrete_Cost_Summary` (Planned vs Actual Concrete m3 & Cost L.E. by Floor FL -> URF)
      - Sheet 3 (Optional, when `include_elements=1` or from 3D Viewer): `BIM_Elements_Progress`
    """
    paused_date = _fmt_iso(request.GET.get("date")) or "2026-11-01"
    scope = (request.GET.get("scope") or "due").strip().lower()  # due | active | all
    block = (request.GET.get("block") or "ALL").strip()
    wbs_code = (request.GET.get("wbs") or "").strip()
    act_id = (request.GET.get("activity_id") or "").strip()
    guids_raw = (request.GET.get("globalIds") or "").strip()
    include_elements = request.GET.get("include_elements") == "1" or bool(guids_raw)

    where, params = ["1=1"], []
    if block and block != "ALL":
        where.append("a.block_villa = %s")
        params.append(block)
    if wbs_code:
        where.append("a.wbs_code = %s")
        params.append(wbs_code)
    if act_id:
        where.append("a.activity_id = %s")
        params.append(act_id)

    if scope == "active" and not act_id and not wbs_code:
        where.append("a.bl_start <= %s AND a.bl_finish >= %s")
        params += [paused_date, paused_date]
    elif scope == "due" and not act_id and not wbs_code:
        where.append("a.bl_start <= %s")
        params.append(paused_date)

    with connection.cursor() as cur:
        cur.execute(f"""
            SELECT a.*, COALESCE(w.wbs_name, a.wbs_code) as wbs_name,
                   COALESCE(w.ifc_conc_m3, 0) as wbs_ifc_m3,
                   COALESCE(w.xer_conc_m3, 0) as wbs_xer_m3
            FROM schedule_activities a
            LEFT JOIN wbs_nodes w ON w.wbs_code = a.wbs_code
            WHERE {' AND '.join(where)}
            ORDER BY a.xer_seq_order, a.floor_order, a.bl_start, a.activity_id
        """, params)
        acts = dictfetchall(cur)

        cur.execute("""
            SELECT w.floor, w.floor_order,
                   ROUND(SUM(w.ifc_conc_m3), 2) as ifc_m3,
                   ROUND(SUM(w.xer_conc_m3), 2) as xer_m3,
                   ROUND(SUM(w.budgeted_cost), 2) as bud_cost,
                   ROUND(SUM(CASE WHEN w.bl_finish <= %s THEN w.ifc_conc_m3 ELSE 0 END), 2) as planned_ifc_m3,
                   ROUND(SUM(CASE WHEN w.bl_finish <= %s THEN w.budgeted_cost ELSE 0 END), 2) as planned_cost
            FROM wbs_nodes w
            GROUP BY w.floor, w.floor_order
            ORDER BY w.floor_order
        """, [paused_date, paused_date])
        floor_rows = dictfetchall(cur)

        cur.execute("""
            SELECT floor,
                   ROUND(SUM(actual_cost), 2) as act_cost,
                   ROUND(SUM(CASE WHEN stage_code = 'POUR' THEN actual_qty ELSE 0 END), 2) as act_conc_m3
            FROM schedule_activities
            GROUP BY floor
        """)
        act_by_fl = {r[0]: (r[1] or 0.0, r[2] or 0.0) for r in cur.fetchall()}

        el_rows = []
        if include_elements:
            ew, ep = ["1=1"], []
            if guids_raw:
                glist = [g.strip() for g in guids_raw.split(",") if g.strip()][:500]
                ew.append(f"e.globalid IN ({','.join(['%s']*len(glist))})")
                ep += glist
            elif wbs_code:
                ew.append("e.wbs_code = %s")
                ep.append(wbs_code)
            elif act_id:
                ew.append("e.activity_id = %s")
                ep.append(act_id)
            else:
                if block and block != "ALL":
                    ew.append("e.block_villa = %s")
                    ep.append(block)
            cur.execute(f"""
                SELECT e.globalid, e.tag, e.ifc_class, e.type_revit, e.model, e.floor_group, e.zone_id,
                       e.wbs_code, e.wbs_group, e.activity_id, e.activity_name, e.stage_code,
                       e.volume_m3, a.bl_start, a.bl_finish,
                       COALESCE(p.actual_start, a.actual_start) as actual_start,
                       COALESCE(p.actual_finish, a.actual_finish) as actual_finish,
                       COALESCE(p.pct_physical, a.pct_physical, 0) as pct_physical,
                       COALESCE(p.qty_actual, ROUND(e.volume_m3 * COALESCE(a.pct_physical,0)/100.0, 2)) as actual_vol_m3,
                       a.planned_qty, a.actual_qty, a.qty_unit, a.remaining_d
                FROM elements e
                LEFT JOIN schedule_activities a ON a.activity_id = e.activity_id
                LEFT JOIN progress p ON p.element_id = e.id
                WHERE {' AND '.join(ew)}
                ORDER BY e.floor_order, e.wbs_code, e.globalid, e.activity_id
                LIMIT 15000
            """, ep)
            el_rows = dictfetchall(cur)

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Activity_Progress"

    hdr_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    ref_fill = PatternFill("solid", fgColor="1E3A8A")
    edit_fill = PatternFill("solid", fgColor="B45309")
    edit_cell_fill = PatternFill("solid", fgColor="FEF9C3")
    thin = Side(border_style="thin", color="CBD5E1")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    headers = [
        ("Activity ID", False), ("WBS Code", False), ("WBS Name", False), ("Block", False),
        ("Floor", False), ("Structural Element", False), ("Activity Name", False), ("Stage", False),
        ("BL Start", False), ("BL Finish", False), ("Orig Dur (d)", False),
        ("Schedule % Complete", False),
        ("Planned Qty", False), ("Unit", False), ("Budgeted Cost (USD)", False),
        (f"Status @ {paused_date}", False),
        ("Actual Start (YYYY-MM-DD)", True), ("Actual Finish (YYYY-MM-DD)", True),
        ("Actual Qty", True), ("Physical % Complete", True), ("Remaining Duration (d)", True),
        ("Actual Cost (USD)", True), ("Remarks / Updated By", True),
    ]

    for col_idx, (title, is_edit) in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col_idx, value=title)
        cell.font = hdr_font
        cell.fill = edit_fill if is_edit else ref_fill
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = border
    ws.row_dimensions[1].height = 28
    ws.freeze_panes = "H2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{max(2, len(acts) + 1)}"

    for r_idx, a in enumerate(acts, 2):
        bl_s = a.get("bl_start") or ""
        bl_f = a.get("bl_finish") or ""
        if bl_f and bl_f < paused_date:
            st_at = "Scheduled Complete"
        elif bl_s and bl_s <= paused_date <= bl_f:
            st_at = "Active @ Date"
        else:
            st_at = "Not Started"
        sched_pct_at = _compute_schedule_pct(bl_s, bl_f, paused_date)

        row_vals = [
            a["activity_id"], a["wbs_code"], a.get("wbs_name") or "", a.get("block_villa") or "",
            a.get("floor") or "", a.get("structural_element") or "", a.get("activity_name") or "",
            a.get("stage_code") or "", bl_s, bl_f, a.get("original_duration") or 0,
            sched_pct_at,
            a.get("planned_qty") or 0, a.get("qty_unit") or "m3", a.get("budgeted_cost") or 0,
            st_at,
            a.get("actual_start") or "", a.get("actual_finish") or "",
            a.get("actual_qty") or 0, a.get("pct_physical") or 0,
            a["remaining_d"] if a.get("remaining_d") is not None else (a.get("original_duration") or 0),
            a.get("actual_cost") or 0, a.get("updated_by") or "",
        ]
        for c_idx, val in enumerate(row_vals, 1):
            c = ws.cell(row=r_idx, column=c_idx, value=val)
            c.border = border
            if headers[c_idx - 1][1]:
                c.fill = edit_cell_fill

    col_widths = [22, 24, 24, 8, 8, 16, 36, 9, 12, 12, 11, 14, 13, 8, 16, 18, 16, 16, 13, 14, 14, 15, 18]
    for i, w in enumerate(col_widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w

    # Sheet 2: Floor Concrete & Cost Summary
    ws2 = wb.create_sheet("Floor_Concrete_Cost_Summary")
    s2_headers = [
        "Floor", "Total IFC Concrete (m3)", "Total XER Concrete (m3)",
        f"Planned Concrete by {paused_date} (m3)", "Actual Poured Concrete (m3)", "Concrete % Complete",
        "Total Budgeted Cost (USD)", f"Planned Cost by {paused_date} (USD)", "Actual Cost (USD)", "Cost % Complete"
    ]
    for c_idx, h in enumerate(s2_headers, 1):
        cell = ws2.cell(row=1, column=c_idx, value=h)
        cell.font = hdr_font
        cell.fill = ref_fill
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = border
    ws2.row_dimensions[1].height = 28

    for r_idx, fr in enumerate(floor_rows, 2):
        fl = fr["floor"]
        act_cost, act_conc = act_by_fl.get(fl, (0.0, 0.0))
        tot_ifc = fr["ifc_m3"] or 0.0
        tot_cost = fr["bud_cost"] or 0.0
        conc_pct = round((act_conc / tot_ifc * 100.0), 1) if tot_ifc > 0 else 0.0
        cost_pct = round((act_cost / tot_cost * 100.0), 1) if tot_cost > 0 else 0.0
        vals = [
            fl, tot_ifc, fr["xer_m3"] or 0.0, fr["planned_ifc_m3"] or 0.0, act_conc, conc_pct,
            tot_cost, fr["planned_cost"] or 0.0, act_cost, cost_pct
        ]
        for c_idx, v in enumerate(vals, 1):
            c = ws2.cell(row=r_idx, column=c_idx, value=v)
            c.border = border
    for i in range(1, len(s2_headers) + 1):
        ws2.column_dimensions[get_column_letter(i)].width = 18

    # Sheet 3: Optional BIM Elements + Activity Progress (3D Viewer Extraction)
    if include_elements and el_rows:
        ws3 = wb.create_sheet("BIM_Elements_Progress")
        s3_headers = [
            "GlobalId", "Revit Tag", "IFC Class", "Type (Revit)", "Block", "Floor", "Zone",
            "WBS Code", "WBS Name", "Activity ID", "Activity Name", "Stage",
            "Element Volume (m3)", "BL Start", "BL Finish", "Schedule % Complete",
            "Actual Start", "Actual Finish", "Physical %", "Actual Element Vol (m3)",
            "Activity Planned Qty", "Activity Actual Qty", "Unit", "Remaining Dur (d)"
        ]
        for c_idx, h in enumerate(s3_headers, 1):
            cell = ws3.cell(row=1, column=c_idx, value=h)
            cell.font = hdr_font
            cell.fill = ref_fill
            cell.border = border
        for r_idx, er in enumerate(el_rows, 2):
            vals = [
                er["globalid"], er["tag"], er["ifc_class"], er["type_revit"], er["model"],
                er["floor_group"], er["zone_id"], er["wbs_code"], er["wbs_group"],
                er["activity_id"], er["activity_name"], er["stage_code"],
                er["volume_m3"], er["bl_start"], er["bl_finish"],
                _compute_schedule_pct(er.get("bl_start"), er.get("bl_finish"), paused_date),
                er["actual_start"] or "", er["actual_finish"] or "", er["pct_physical"] or 0,
                er["actual_vol_m3"] or 0, er["planned_qty"] or 0, er["actual_qty"] or 0,
                er["qty_unit"] or "m3", er["remaining_d"] or 0
            ]
            for c_idx, v in enumerate(vals, 1):
                ws3.cell(row=r_idx, column=c_idx, value=v)
        ws3.freeze_panes = "B2"

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    fname = f"Activity_Progress_{paused_date}_{scope}.xlsx"
    resp = HttpResponse(
        buf.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    resp["Content-Disposition"] = f'attachment; filename="{fname}"'
    return resp


@csrf_exempt
def api_progress_import_excel(request):
    """
    Imports updated Activity Progress (Schedule % Complete, Actual Start, Actual Finish, Actual Qty,
    Physical % Complete, Remaining Duration, Actual Cost USD) from an uploaded .xlsx file.
    Works from 4D Timeline, Primavera P6 Tracker, and 3D BIM Viewer.
    """
    if request.method != "POST":
        return JsonResponse({"ok": False, "error": "POST required"}, status=405)
    fobj = request.FILES.get("file")
    if not fobj:
        return JsonResponse({"ok": False, "error": "No Excel (.xlsx) file uploaded"}, status=400)

    try:
        wb = openpyxl.load_workbook(fobj, data_only=True)
    except Exception as exc:
        return JsonResponse({"ok": False, "error": f"Invalid Excel file: {exc}"}, status=400)

    ws = wb["Activity_Progress"] if "Activity_Progress" in wb.sheetnames else wb.active
    rows_iter = list(ws.iter_rows(values_only=True))
    if len(rows_iter) < 2:
        return JsonResponse({"ok": False, "error": "Excel sheet has no data rows"}, status=400)

    raw_hdrs = [str(h or "").strip().lower() for h in rows_iter[0]]

    def find_col(*needles):
        for nd in needles:
            for idx, h in enumerate(raw_hdrs):
                if nd in h:
                    return idx
        return -1

    c_aid = find_col("activity id", "activity_id", "task_code")
    if c_aid < 0:
        return JsonResponse({"ok": False, "error": "Could not find 'Activity ID' column in Excel sheet"}, status=400)

    c_spct = find_col("schedule % complete", "schedule %", "schedule_pct")
    c_as = find_col("actual start", "actual_start")
    c_af = find_col("actual finish", "actual_finish")
    c_aqty = find_col("actual qty", "actual_qty", "activity actual qty")
    c_pct = find_col("physical % complete", "physical %", "pct_physical", "performance %")
    c_rem = find_col("remaining dur", "remaining_d")
    c_acost = find_col("actual cost", "actual_cost")
    c_remk = find_col("remarks", "updated by")

    now = datetime.now().isoformat(timespec="seconds")
    updated_acts = 0
    updated_els = 0
    skipped = 0
    seen_aids = set()

    with connection.cursor() as cur:
        _ensure_snapshot_tables(cur)
        for row in rows_iter[1:]:
            if not row or c_aid >= len(row):
                continue
            aid = str(row[c_aid] or "").strip()
            if not aid or aid in seen_aids:
                continue

            body = {}
            if c_spct >= 0 and c_spct < len(row) and row[c_spct] not in (None, ""):
                v = _safe_float(row[c_spct])
                if v is not None:
                    body["schedule_pct"] = v
            if c_as >= 0 and c_as < len(row) and row[c_as] not in (None, ""):
                body["actual_start"] = _fmt_iso(row[c_as])
            if c_af >= 0 and c_af < len(row) and row[c_af] not in (None, ""):
                body["actual_finish"] = _fmt_iso(row[c_af])
            if c_aqty >= 0 and c_aqty < len(row) and row[c_aqty] not in (None, ""):
                v = _safe_float(row[c_aqty])
                if v is not None:
                    body["actual_qty"] = v
            if c_pct >= 0 and c_pct < len(row) and row[c_pct] not in (None, ""):
                v = _safe_float(row[c_pct])
                if v is not None:
                    body["pct_physical"] = v
            if c_rem >= 0 and c_rem < len(row) and row[c_rem] not in (None, ""):
                v = _safe_float(row[c_rem])
                if v is not None:
                    body["remaining_d"] = v
            if c_acost >= 0 and c_acost < len(row) and row[c_acost] not in (None, ""):
                v = _safe_float(row[c_acost])
                if v is not None:
                    body["actual_cost"] = v

            if not body:
                skipped += 1
                continue

            by = str(row[c_remk]).strip() if (c_remk >= 0 and c_remk < len(row) and row[c_remk]) else "excel_import"
            act_obj, n_el = _apply_activity_progress(cur, aid, body, now, by)
            if act_obj:
                seen_aids.add(aid)
                updated_acts += 1
                updated_els += n_el
            else:
                skipped += 1

        report_date = _fmt_iso(request.POST.get("data_date"))
        if report_date:
            cur.execute("""
                INSERT INTO settings (key, value) VALUES ('data_date', %s)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """, [report_date])

    return JsonResponse({
        "ok": True,
        "updated_activities": updated_acts,
        "updated_elements": updated_els,
        "skipped_rows": skipped,
    })


@csrf_exempt
def api_p6_relationship(request):
    body = json.loads(request.body.decode("utf-8") or "{}")
    action = body.get("action", "add")

    with connection.cursor() as cur:
        if request.method == "DELETE" or action == "delete":
            rel_id = body.get("id")
            cur.execute("DELETE FROM activity_relationships WHERE id = %s", [rel_id])
            return JsonResponse({"ok": True, "deleted_id": rel_id})

        if action == "update":
            rel_id = body.get("id")
            rel_type = body.get("rel_type", "FS")
            lag_days = float(body.get("lag_days") or 0)
            is_driving = 1 if body.get("is_driving", True) else 0
            cur.execute("""
                UPDATE activity_relationships
                SET rel_type = %s, lag_days = %s, is_driving = %s
                WHERE id = %s
            """, [rel_type, lag_days, is_driving, rel_id])
            cur.execute("SELECT * FROM activity_relationships WHERE id = %s", [rel_id])
            return JsonResponse({"ok": True, "relationship": dictfetchall(cur)[0]})

        pred_id = (body.get("pred_activity_id") or "").strip()
        succ_id = (body.get("succ_activity_id") or "").strip()
        rel_type = (body.get("rel_type") or "FS").strip()
        lag_days = float(body.get("lag_days") or 0)

        if not pred_id or not succ_id:
            return JsonResponse({"ok": False, "error": "pred_activity_id and succ_activity_id required"}, status=400)

        cur.execute("SELECT activity_name, bl_start, bl_finish, is_critical FROM schedule_activities WHERE activity_id = %s", [pred_id])
        p_row = cur.fetchone()
        cur.execute("SELECT activity_name, bl_start, bl_finish, is_critical FROM schedule_activities WHERE activity_id = %s", [succ_id])
        s_row = cur.fetchone()

        p_name = p_row[0] if p_row else (body.get("pred_activity_name") or pred_id)
        p_s = p_row[1] if p_row else ""
        p_f = p_row[2] if p_row else ""
        p_crit = int(p_row[3] or 0) if p_row else 0

        s_name = s_row[0] if s_row else (body.get("succ_activity_name") or succ_id)
        s_s = s_row[1] if s_row else ""
        s_f = s_row[2] if s_row else ""

        cur.execute("""
            INSERT INTO activity_relationships (
                pred_activity_id, pred_activity_name, succ_activity_id, succ_activity_name,
                rel_type, lag_days, is_critical, is_driving,
                pred_start, pred_finish, succ_start, succ_finish
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, [pred_id, p_name, succ_id, s_name, rel_type, lag_days, p_crit, 1, p_s, p_f, s_s, s_f])
        new_id = cur.lastrowid
        cur.execute("SELECT * FROM activity_relationships WHERE id = %s", [new_id])
        return JsonResponse({"ok": True, "relationship": dictfetchall(cur)[0]})


@csrf_exempt
def api_p6_resource(request):
    body = json.loads(request.body.decode("utf-8") or "{}")
    action = body.get("action", "add")

    with connection.cursor() as cur:
        if request.method == "DELETE" or action == "delete":
            rid = body.get("id")
            cur.execute("DELETE FROM activity_resources WHERE id = %s", [rid])
            return JsonResponse({"ok": True, "deleted_id": rid})

        if action == "update":
            rid = body.get("id")
            b_u = float(body.get("budgeted_units") or 0)
            a_u = float(body.get("actual_units") or 0)
            rem_u = float(body.get("remaining_units") if body.get("remaining_units") not in [None, ""] else max(0.0, b_u - a_u))
            is_prim = 1 if body.get("is_primary") else 0
            role = body.get("role_name") or ""
            cost_acct = body.get("cost_account") or ""
            cur.execute("""
                UPDATE activity_resources
                SET budgeted_units = %s,
                    actual_units = %s,
                    remaining_units = %s,
                    is_primary = %s,
                    role_name = %s,
                    cost_account = %s
                WHERE id = %s
            """, [round(b_u, 2), round(a_u, 2), round(rem_u, 2), is_prim, role, cost_acct, rid])
            cur.execute("SELECT * FROM activity_resources WHERE id = %s", [rid])
            return JsonResponse({"ok": True, "resource": dictfetchall(cur)[0]})

        aid = (body.get("activity_id") or "").strip()
        id_name = (body.get("rsrc_id_name") or "").strip()
        rtype = (body.get("rsrc_type") or "RT_Labor").strip()
        b_u = float(body.get("budgeted_units") or 0)
        a_u = float(body.get("actual_units") or 0)
        rem_u = max(0.0, b_u - a_u)
        price = body.get("price_per_unit") or "0*"
        role = body.get("role_name") or ""
        cost_acct = body.get("cost_account") or ""

        cur.execute("""
            INSERT INTO activity_resources (
                activity_id, rsrc_short_name, rsrc_name, rsrc_id_name, rsrc_type,
                unit_abbrev, price_per_unit, rate_type, rate_source, is_primary,
                budgeted_units, actual_units, remaining_units, remaining_per_time,
                role_name, cost_account
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, 'Price / Unit', 'Resource', %s, %s, %s, %s, %s, %s, %s)
        """, [
            aid, id_name.split(".")[0], id_name, id_name, rtype,
            "", price, 1 if rtype == "RT_Labor" else 0,
            round(b_u, 2), round(a_u, 2), round(rem_u, 2), f"{round(rem_u, 1)}/d",
            role, cost_acct
        ])
        new_id = cur.lastrowid
        cur.execute("SELECT * FROM activity_resources WHERE id = %s", [new_id])
        return JsonResponse({"ok": True, "resource": dictfetchall(cur)[0]})


@csrf_exempt
def api_p6_import_xer(request):
    """
    Uploads an updated Primavera P6 .xer file:
      1. Auto-reads the XER Data Date (`%T PROJECT.last_recalc_date`) & Project Short Name.
      2. Stores the update into one of the 3 Updated Schedule slots (`slot=1|2|3`) in `schedule_snapshots`
         and `snapshot_activities` (including forecast `early_start_date`/`early_end_date`).
      3. Syncs `schedule_activities`, `xer_tasks_full`, and `settings.data_date` / `active_slot`.
    """
    if request.method != "POST":
        return JsonResponse({"ok": False, "error": "POST required"}, status=405)

    xer_text = ""
    src_filename = ""
    slot_raw = request.POST.get("slot") or "1"
    custom_label = (request.POST.get("label") or "").strip()

    if request.FILES.get("file"):
        fobj = request.FILES["file"]
        src_filename = getattr(fobj, "name", "") or "updated.xer"
        xer_text = fobj.read().decode("latin1", errors="replace")
    else:
        import base64, gzip as _gzip
        body = json.loads(request.body.decode("utf-8") or "{}")
        if body.get("xer_gzip_b64"):
            raw_gz = base64.b64decode(body["xer_gzip_b64"])
            xer_text = _gzip.decompress(raw_gz).decode("latin1", errors="replace")
        else:
            xer_text = body.get("xer_content") or ""
        slot_raw = str(body.get("slot") or "1")
        custom_label = (body.get("label") or "").strip()
        src_filename = body.get("filename") or "updated.xer"

    if not xer_text:
        return JsonResponse({"ok": False, "error": "No XER content uploaded"}, status=400)

    try:
        slot = max(1, min(3, int(str(slot_raw).replace("slot_", ""))))
    except ValueError:
        slot = 1

    now = datetime.now().isoformat(timespec="seconds")
    updated_count = 0
    completed_count = 0
    in_progress_count = 0
    xer_data_date = None
    xer_proj_name = ""

    # First pass over PROJECT & TASK rows
    parsed_tasks = []
    cur_table = None
    fields = []
    for line in xer_text.splitlines():
        if line.startswith("%T\t"):
            cur_table = line.strip().split("\t")[1]
            fields = []
        elif line.startswith("%F\t") and cur_table in ("PROJECT", "TASK"):
            fields = line.strip().split("\t")[1:]
        elif line.startswith("%R\t") and fields:
            vals = line.rstrip("\r\n").split("\t")[1:]
            row = dict(zip(fields, vals))
            if cur_table == "PROJECT":
                dd = _fmt_iso(row.get("last_recalc_date") or row.get("plan_start_date"))
                if dd and not xer_data_date:
                    xer_data_date = dd
                if not xer_proj_name:
                    xer_proj_name = (row.get("proj_short_name") or "").strip()
            elif cur_table == "TASK":
                parsed_tasks.append(row)

    with connection.cursor() as cur:
        _ensure_snapshot_tables(cur)
        if not xer_data_date:
            cur.execute("SELECT value FROM settings WHERE key='data_date'")
            rr = cur.fetchone()
            xer_data_date = rr[0] if rr else datetime.now().strftime("%Y-%m-%d")

        cur.execute("""
            SELECT activity_id, wbs_code, day_hr_cnt, planned_qty, budgeted_cost, bl_start, bl_finish
            FROM schedule_activities
        """)
        known_acts = {
            r[0]: (r[1], float(r[2] or 10.0), float(r[3] or 0.0), float(r[4] or 0.0), r[5], r[6])
            for r in cur.fetchall()
        }

        cur.execute("DELETE FROM snapshot_activities WHERE slot = %s", [slot])
        snap_batch = []
        sched_upd_batch = []
        full_upd_batch = []

        for row in parsed_tasks:
            tcode = (row.get("task_code") or "").strip()
            if not tcode:
                continue
            pct = round(float(row.get("phys_complete_pct") or 0.0), 2)
            act_s = _fmt_iso(row.get("act_start_date"))
            act_f = _fmt_iso(row.get("act_end_date"))
            early_s = _fmt_iso(row.get("early_start_date") or row.get("target_start_date"))
            early_f = _fmt_iso(row.get("early_end_date") or row.get("target_end_date"))
            status_code = row.get("status_code") or (
                "TK_Complete" if (pct >= 100 or act_f) else ("TK_Active" if (pct > 0 or act_s) else "TK_NotStart")
            )
            if status_code == "TK_Complete" and pct < 100:
                pct = 100.0

            if tcode in known_acts:
                wcode, day_hr, p_qty, b_cost, bl_s, bl_f = known_acts[tcode]
                rem_d = round(float(row.get("remain_drtn_hr_cnt") or 0.0) / day_hr, 1)
                tf_d = round(float(row.get("total_float_hr_cnt") or 0.0) / day_hr, 1)
                ff_d = round(float(row.get("free_float_hr_cnt") or 0.0) / day_hr, 1)
                a_qty = round(p_qty * pct / 100.0, 2)
                rem_qty = round(max(0.0, p_qty - a_qty), 2)
                a_cost = round(b_cost * pct / 100.0, 2)
                fc_s = early_s or act_s or bl_s
                fc_f = early_f or act_f or bl_f
                sched_pct = _compute_schedule_pct(bl_s, bl_f, xer_data_date)

                if pct >= 100 or status_code == "TK_Complete":
                    completed_count += 1
                elif pct > 0 or act_s or status_code == "TK_Active":
                    in_progress_count += 1

                sched_upd_batch.append((
                    pct, sched_pct, rem_d, a_qty, rem_qty, a_cost, tf_d, ff_d,
                    act_s, act_f, fc_s, fc_f, status_code, now, f"xer_slot_{slot}", tcode
                ))
                snap_batch.append((
                    slot, tcode, wcode, act_s, act_f, fc_s, fc_f,
                    pct, sched_pct, rem_d, a_qty, a_cost, tf_d, ff_d, status_code
                ))
                updated_count += 1

            rem_full = round(float(row.get("remain_drtn_hr_cnt") or 0.0) / 10.0, 1)
            full_upd_batch.append((pct, act_s, act_f, rem_full, pct, status_code, tcode))

        if sched_upd_batch:
            cur.executemany("""
                UPDATE schedule_activities
                SET pct_physical = %s,
                    schedule_pct = %s,
                    remaining_d = %s,
                    actual_qty = %s,
                    remaining_qty = %s,
                    actual_cost = %s,
                    total_float = %s,
                    free_float = %s,
                    actual_start = %s,
                    actual_finish = %s,
                    forecast_start = %s,
                    forecast_finish = %s,
                    status_code = %s,
                    updated_at = %s,
                    updated_by = %s
                WHERE activity_id = %s
            """, sched_upd_batch)

        if full_upd_batch:
            cur.executemany("""
                UPDATE xer_tasks_full
                SET pct_phys = %s,
                    act_start = %s,
                    act_finish = %s,
                    rem_dur = %s,
                    actual_qty = ROUND(COALESCE(planned_qty, 0) * %s / 100.0, 2),
                    status_code = %s
                WHERE task_code = %s
            """, full_upd_batch)

        if snap_batch:
            cur.executemany("""
                INSERT INTO snapshot_activities (
                    slot, activity_id, wbs_code, actual_start, actual_finish,
                    forecast_start, forecast_finish, pct_physical, schedule_pct,
                    remaining_d, actual_qty, actual_cost, total_float, free_float, status_code
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT(slot, activity_id) DO UPDATE SET
                    wbs_code = excluded.wbs_code,
                    actual_start = excluded.actual_start,
                    actual_finish = excluded.actual_finish,
                    forecast_start = excluded.forecast_start,
                    forecast_finish = excluded.forecast_finish,
                    pct_physical = excluded.pct_physical,
                    schedule_pct = excluded.schedule_pct,
                    remaining_d = excluded.remaining_d,
                    actual_qty = excluded.actual_qty,
                    actual_cost = excluded.actual_cost,
                    total_float = excluded.total_float,
                    free_float = excluded.free_float,
                    status_code = excluded.status_code
            """, snap_batch)

        label = custom_label or (f"Update {slot} · {xer_proj_name} ({xer_data_date})" if xer_proj_name else f"Updated Schedule {slot} ({xer_data_date})")
        cur.execute("""
            INSERT INTO schedule_snapshots (
                slot, name, data_date, source_filename, updated_at,
                activities_count, completed_count, in_progress_count
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT(slot) DO UPDATE SET
                name = excluded.name,
                data_date = excluded.data_date,
                source_filename = excluded.source_filename,
                updated_at = excluded.updated_at,
                activities_count = excluded.activities_count,
                completed_count = excluded.completed_count,
                in_progress_count = excluded.in_progress_count
        """, [slot, label, xer_data_date, src_filename, now, updated_count, completed_count, in_progress_count])

        cur.execute("""
            INSERT INTO settings (key, value) VALUES ('data_date', %s)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
        """, [xer_data_date])
        cur.execute("""
            INSERT INTO settings (key, value) VALUES ('active_slot', %s)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
        """, [str(slot)])
        snapshots, active_slot = _get_snapshots_list(cur)

    return JsonResponse({
        "ok": True,
        "slot": slot,
        "label": label,
        "data_date": xer_data_date,
        "updated_activities": updated_count,
        "completed_count": completed_count,
        "in_progress_count": in_progress_count,
        "active_slot": active_slot,
        "snapshots": snapshots,
    })


def api_schedule_hierarchy(request):
    block_filter = request.GET.get("block_villa", "").strip()
    where_wbs, params_wbs = ["1=1"], []
    if block_filter and block_filter != "ALL":
        where_wbs.append("w.block_villa = %s")
        params_wbs.append(block_filter)

    with connection.cursor() as cur:
        cur.execute(f"""
            SELECT w.*
            FROM wbs_nodes w
            WHERE {' AND '.join(where_wbs)}
            ORDER BY w.xer_seq_order, w.floor_order, w.bl_start, w.wbs_code
        """, params_wbs)
        wbs_nodes = dictfetchall(cur)

        cur.execute(f"""
            SELECT a.*,
                   COALESCE(w.ifc_elements_count, 0) as matched_elements,
                   COALESCE(ep.n_done, 0) as done_elements,
                   COALESCE(ep.avg_el_pct, a.pct_physical, 0) as effective_pct
            FROM schedule_activities a
            LEFT JOIN wbs_nodes w ON w.wbs_code = a.wbs_code
            LEFT JOIN (
                SELECT activity_id,
                       SUM(CASE WHEN COALESCE(pct_physical, 0) >= 100 THEN 1 ELSE 0 END) as n_done,
                       AVG(COALESCE(pct_physical, 0)) as avg_el_pct
                FROM progress
                GROUP BY activity_id
            ) ep ON ep.activity_id = a.activity_id
            WHERE {' AND '.join(where_wbs).replace('w.', 'a.')}
            ORDER BY a.xer_seq_order, a.floor_order, a.bl_start, a.activity_id
        """, params_wbs)
        activities = dictfetchall(cur)

        cur.execute("SELECT value FROM settings WHERE key='data_date'")
        dd_row = cur.fetchone()
        data_date = dd_row[0] if dd_row else "2025-11-24"

        cur.execute("SELECT DISTINCT block_villa FROM wbs_nodes WHERE block_villa != '' ORDER BY block_villa")
        blocks = [r[0] for r in cur.fetchall()]

        cur.execute("SELECT DISTINCT floor, floor_order FROM wbs_nodes WHERE floor != '' ORDER BY floor_order")
        floors = [r[0] for r in cur.fetchall()]

        cur.execute("""
            SELECT DISTINCT zone_id, zone_group, floor_group, floor_order
            FROM elements
            WHERE zone_id IS NOT NULL AND zone_id != ''
            ORDER BY floor_order, zone_id
        """)
        zones = dictfetchall(cur)

    return JsonResponse({
        "wbs_nodes": wbs_nodes,
        "activities": activities,
        "blocks": blocks,
        "floors": floors,
        "zones": zones,
        "data_date": data_date,
    })


def api_elements(request):
    args = request.GET
    where, params = ["1=1"], []
    for col, key in [
        ("block_villa", "block_villa"),
        ("floor_group", "floor"),
        ("wbs_code", "wbs_code"),
        ("activity_id", "activity_id"),
        ("zone_id", "zone_id"),
        ("stage_code", "stage_code"),
        ("structural_element", "structural_element"),
    ]:
        v = args.get(key, "").strip()
        if v and v != "ALL":
            where.append(f"e.{col} = %s")
            params.append(v)

    search = args.get("search", "").strip()
    if search:
        where.append("(e.globalid LIKE %s OR e.tag LIKE %s OR e.mark_ref LIKE %s OR e.activity_id LIKE %s OR e.activity_name LIKE %s OR e.wbs_code LIKE %s)")
        params += [f"%{search}%"] * 6

    status = args.get("status", "").strip()
    if status == "done":
        where.append("COALESCE(p.pct_physical, 0) >= 100")
    elif status == "open":
        where.append("COALESCE(p.pct_physical, 0) = 0")
    elif status == "started":
        where.append("COALESCE(p.pct_physical, 0) > 0 AND COALESCE(p.pct_physical, 0) < 100")

    limit = min(int(args.get("limit", 200)), 1000)
    offset = int(args.get("offset", 0))

    base_sql = f"FROM elements e LEFT JOIN progress p ON p.element_id = e.id LEFT JOIN schedule_activities sa ON sa.activity_id = e.activity_id WHERE {' AND '.join(where)}"

    with connection.cursor() as cur:
        cur.execute(f"SELECT COUNT(*) {base_sql}", params)
        total = cur.fetchone()[0]

        cur.execute(f"SELECT COUNT(DISTINCT e.globalid) {base_sql}", params)
        distinct_elements = cur.fetchone()[0]

        cur.execute(f"""
            SELECT e.*,
                   COALESCE(p.actual_start, sa.actual_start) as actual_start,
                   COALESCE(p.actual_finish, sa.actual_finish) as actual_finish,
                   COALESCE(p.pct_physical, sa.pct_physical, 0) as pct_physical,
                   COALESCE(p.remaining_d, sa.remaining_d, e.duration_d) as remaining_d,
                   p.qty_actual,
                   sa.planned_qty, sa.actual_qty, sa.qty_unit, sa.budgeted_cost, sa.actual_cost,
                   p.updated_at
            {base_sql}
            ORDER BY e.floor_order, e.zone_id, e.bl_start, e.activity_id, e.id
            LIMIT %s OFFSET %s
        """, params + [limit, offset])
        rows = dictfetchall(cur)

    return JsonResponse({
        "total": total,
        "distinct_elements": distinct_elements,
        "rows": rows,
    })


def api_elements_by_globalid(request):
    guids_raw = request.GET.get("globalIds", "")
    guids = [g.strip() for g in guids_raw.split(",") if g.strip()][:500]
    if not guids:
        return JsonResponse({"rows": []})

    placeholders = ",".join(["%s"] * len(guids))
    with connection.cursor() as cur:
        cur.execute(f"""
            SELECT e.*,
                   p.actual_start,
                   p.actual_finish,
                   COALESCE(p.pct_physical, 0) as pct_physical,
                   COALESCE(p.remaining_d, e.duration_d) as remaining_d,
                   p.qty_actual,
                   p.updated_at
            FROM elements e
            LEFT JOIN progress p ON p.element_id = e.id
            WHERE e.globalid IN ({placeholders})
            ORDER BY e.floor_order, e.bl_start, e.activity_id
            LIMIT 1000
        """, guids)
        rows = dictfetchall(cur)

    return JsonResponse({"rows": rows})


def api_wbs_guids(request):
    wbs_code = request.GET.get("wbs_code", "").strip()
    activity_id = request.GET.get("activity_id", "").strip()
    floor = request.GET.get("floor", "").strip()

    where, params = ["1=1"], []
    if activity_id:
        where.append("activity_id = %s")
        params.append(activity_id)
    if wbs_code:
        where.append("wbs_code = %s")
        params.append(wbs_code)
    if floor and floor != "ALL":
        where.append("floor_group = %s")
        params.append(floor)

    with connection.cursor() as cur:
        cur.execute(f"SELECT DISTINCT globalid FROM elements WHERE {' AND '.join(where)} LIMIT 5000", params)
        guids = [r[0] for r in cur.fetchall() if r[0]]
        if not wbs_code and activity_id:
            cur.execute("SELECT wbs_code FROM schedule_activities WHERE activity_id = %s", [activity_id])
            row = cur.fetchone()
            if row:
                wbs_code = row[0]

    return JsonResponse({"globalIds": guids, "count": len(guids), "wbs_code": wbs_code})


def api_4d_frame(request):
    target_date = request.GET.get("date", "2026-09-15").strip()
    mode = request.GET.get("mode", "baseline").strip()
    block_filter = request.GET.get("block_villa", "").strip()

    where, params = ["1=1"], []
    if block_filter and block_filter != "ALL":
        where.append("a.block_villa = %s")
        params.append(block_filter)

    with connection.cursor() as cur:
        cur.execute(f"""
            SELECT a.activity_id, a.wbs_code, a.activity_name, a.stage_code, a.stage_label, a.stage_color,
                   a.bl_start, a.bl_finish, a.floor, a.structural_element,
                   a.actual_start, a.actual_finish, COALESCE(a.pct_physical, 0) as pct_physical,
                   COALESCE(w.ifc_elements_count, 0) as wbs_el_count
            FROM schedule_activities a
            LEFT JOIN wbs_nodes w ON w.wbs_code = a.wbs_code
            WHERE {' AND '.join(where)}
            ORDER BY a.bl_start, a.activity_id
        """, params)
        act_rows = cur.fetchall()

        cur.execute("""
            SELECT p.globalid, p.actual_start, p.actual_finish, COALESCE(p.pct_physical, 0), e.stage_color
            FROM progress p
            JOIN elements e ON e.id = p.element_id
            WHERE p.globalid IS NOT NULL
        """)
        prog_rows = cur.fetchall()

    wbs_colors = {}
    active_wbs = set()
    completed_wbs = set()
    wbs_el_counts = {}
    active_activities = []

    for aid, wcode, aname, scode, slabel, scolor, bl_s, bl_f, fl, sel_el, act_s, act_f, pct, el_cnt in act_rows:
        if not wcode:
            continue
        wbs_el_counts[wcode] = el_cnt
        s_date = (act_s or bl_s) if mode == "actual" else bl_s
        f_date = (act_f or bl_f) if mode == "actual" else bl_f
        if not s_date or not f_date:
            continue

        if mode == "actual" and pct >= 100 and (not act_f or act_f <= target_date):
            if wcode not in active_wbs:
                wbs_colors[wcode] = "#10b981"
                completed_wbs.add(wcode)
            continue

        if s_date <= target_date <= f_date:
            wbs_colors[wcode] = scolor or "#3b82f6"
            active_wbs.add(wcode)
            completed_wbs.discard(wcode)
            active_activities.append({
                "activity_id": aid, "wbs_code": wcode, "activity_name": aname,
                "stage_code": scode, "stage_label": slabel, "stage_color": scolor,
                "floor": fl, "structural_element": sel_el, "start": s_date, "finish": f_date,
                "elements_count": el_cnt,
            })
        elif f_date < target_date:
            if wcode not in active_wbs:
                wbs_colors[wcode] = "#10b981"
                completed_wbs.add(wcode)

    stage_colors = {}
    if mode == "actual":
        for guid, act_s, act_f, pct, scolor in prog_rows:
            if pct >= 100 and (not act_f or act_f <= target_date):
                stage_colors[guid] = "#10b981"
            elif act_s and (not act_f or target_date <= act_f) and act_s <= target_date:
                stage_colors[guid] = scolor or "#3b82f6"

    return JsonResponse({
        "date": target_date,
        "mode": mode,
        "wbsColors": wbs_colors,
        "stageColors": stage_colors,
        "activeCount": sum(wbs_el_counts.get(w, 0) for w in active_wbs),
        "completedCount": sum(wbs_el_counts.get(w, 0) for w in completed_wbs),
        "activeActivities": active_activities,
    })


@csrf_exempt
def api_progress_bulk(request):
    if request.method != "POST":
        return JsonResponse({"ok": False, "error": "POST required"}, status=405)

    body = json.loads(request.body.decode("utf-8") or "{}")
    activity_ids = body.get("activity_ids") or []
    data_date = body.get("data_date")

    if not activity_ids and not data_date:
        return JsonResponse({"ok": False, "error": "activity_ids or data_date required"}, status=400)

    now = datetime.now().isoformat(timespec="seconds")
    by = body.get("updated_by") or "django_web"
    updated_elements = 0
    updated_activities = 0

    with connection.cursor() as cur:
        for aid in activity_ids:
            act_obj, n_el = _apply_activity_progress(cur, aid, body, now, by)
            if act_obj:
                updated_activities += 1
                updated_elements += n_el

        if data_date:
            cur.execute("""
                INSERT INTO settings (key, value) VALUES ('data_date', %s)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """, [data_date])

    return JsonResponse({
        "ok": True,
        "updated_elements": updated_elements,
        "updated_activities": updated_activities,
        "data_date": data_date,
    })
