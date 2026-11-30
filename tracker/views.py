import json
from datetime import datetime
from django.shortcuts import render
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.db import connection


def dictfetchall(cursor):
    columns = [col[0] for col in cursor.description]
    return [dict(zip(columns, row)) for row in cursor.fetchall()]


def dashboard(request):
    return render(request, "tracker/dashboard.html")


def api_schedule_hierarchy(request):
    """
    Returns WBS summary nodes (which hold the true IFC element counts, excluding 'Act' rows),
    child 'Act' stage activities with their stage colors and actual progress,
    custom-ordered floors (FL -> B2 -> B1 -> GF -> 1F -> ... -> URF), and summary rollups.
    """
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
            ORDER BY w.floor_order, w.bl_start, w.wbs_code
        """, params_wbs)
        wbs_nodes = dictfetchall(cur)

        # Fast rollup of element counts and progress per activity_id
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
            ORDER BY a.floor_order, a.bl_start, a.activity_id
        """, params_wbs)
        activities = dictfetchall(cur)

        cur.execute("SELECT value FROM settings WHERE key='data_date'")
        dd_row = cur.fetchone()
        data_date = dd_row[0] if dd_row else "2026-06-25"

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
    """
    Filterable, paginated element-stage rows with actual progress, dates, and remaining duration.
    """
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

    base_sql = f"FROM elements e LEFT JOIN progress p ON p.element_id = e.id WHERE {' AND '.join(where)}"

    with connection.cursor() as cur:
        cur.execute(f"SELECT COUNT(*) {base_sql}", params)
        total = cur.fetchone()[0]

        cur.execute(f"SELECT COUNT(DISTINCT e.globalid) {base_sql}", params)
        distinct_elements = cur.fetchone()[0]

        cur.execute(f"""
            SELECT e.*,
                   p.actual_start,
                   p.actual_finish,
                   COALESCE(p.pct_physical, 0) as pct_physical,
                   COALESCE(p.remaining_d, e.duration_d) as remaining_d,
                   p.qty_actual,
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
    """Returns distinct GlobalIds for a given wbs_code, activity_id, or floor so 3D viewer can highlight them."""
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

    return JsonResponse({"globalIds": guids, "count": len(guids), "wbs_code": wbs_code})


def api_4d_frame(request):
    """
    Ultra-fast 4D frame computation for all 12,493 mapped elements:
    Computes `wbsColors` ({wbs_code: '#hex'}) from the 1,764 `schedule_activities` rows
    PLUS `stageColors` ({globalid: '#hex'}) for any element-level actual overrides in `progress`.
    Because SSC_Combined_lean_viewer.html natively maps every element to its WBS code (`L.wbsOf(e)`),
    sending `wbsColors` + custom `stageColors` colors all 12,493 elements in < 5ms!
    """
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

        # Check any custom element-level progress overrides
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
                "activity_id": aid,
                "wbs_code": wcode,
                "activity_name": aname,
                "stage_code": scode,
                "stage_label": slabel,
                "stage_color": scolor,
                "floor": fl,
                "structural_element": sel_el,
                "start": s_date,
                "finish": f_date,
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

    active_el_count = sum(wbs_el_counts.get(w, 0) for w in active_wbs)
    completed_el_count = sum(wbs_el_counts.get(w, 0) for w in completed_wbs)

    return JsonResponse({
        "date": target_date,
        "mode": mode,
        "wbsColors": wbs_colors,
        "stageColors": stage_colors,
        "activeCount": active_el_count,
        "completedCount": completed_el_count,
        "activeActivities": active_activities,
    })


@csrf_exempt
def api_progress_bulk(request):
    """
    Updates actual progress, actual start/finish dates, remaining duration, and data date
    for selected element-stage rows AND/OR schedule activities.
    """
    if request.method != "POST":
        return JsonResponse({"ok": False, "error": "POST required"}, status=405)

    body = json.loads(request.body.decode("utf-8") or "{}")
    element_ids = body.get("element_ids") or []
    activity_ids = body.get("activity_ids") or []
    data_date = body.get("data_date")

    if not element_ids and not activity_ids and not data_date:
        return JsonResponse({"ok": False, "error": "element_ids, activity_ids, or data_date required"}, status=400)

    now = datetime.now().isoformat(timespec="seconds")
    by = body.get("updated_by") or "django_web"
    fields = ["actual_start", "actual_finish", "pct_physical", "remaining_d", "qty_actual"]

    updated_elements = 0
    updated_activities = 0

    with connection.cursor() as cur:
        if activity_ids:
            placeholders = ",".join(["%s"] * len(activity_ids))
            cur.execute(f"SELECT id FROM elements WHERE activity_id IN ({placeholders})", activity_ids)
            act_el_ids = [r[0] for r in cur.fetchall()]
            element_ids = list(set(list(element_ids) + act_el_ids))

        for eid in element_ids:
            cur.execute("SELECT globalid, activity_id, duration_d FROM elements WHERE id = %s", [eid])
            el_meta = cur.fetchone()
            if not el_meta:
                continue
            guid, aid, dur_d = el_meta

            cur.execute("SELECT actual_start, actual_finish, pct_physical, remaining_d, qty_actual FROM progress WHERE element_id = %s", [eid])
            existing = cur.fetchone()
            ex_dict = dict(zip(fields, existing)) if existing else {}

            vals = {}
            for f in fields:
                if f in body and body[f] not in [None, ""]:
                    vals[f] = body[f]
                else:
                    vals[f] = ex_dict.get(f)

            if ("remaining_d" not in body or body["remaining_d"] in [None, ""]) and vals.get("pct_physical") is not None:
                pct_f = float(vals["pct_physical"])
                vals["remaining_d"] = round(max(0.0, float(dur_d or 0) * (1.0 - pct_f / 100.0)), 1)

            cur.execute("""
                INSERT INTO progress (
                    element_id, globalid, activity_id, actual_start, actual_finish,
                    pct_physical, remaining_d, qty_actual, updated_at, updated_by
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT(element_id) DO UPDATE SET
                    globalid = excluded.globalid,
                    activity_id = excluded.activity_id,
                    actual_start = excluded.actual_start,
                    actual_finish = excluded.actual_finish,
                    pct_physical = excluded.pct_physical,
                    remaining_d = excluded.remaining_d,
                    qty_actual = excluded.qty_actual,
                    updated_at = excluded.updated_at,
                    updated_by = excluded.updated_by
            """, [
                eid, guid, aid,
                vals["actual_start"], vals["actual_finish"],
                vals["pct_physical"], vals["remaining_d"], vals["qty_actual"],
                now, by
            ])
            updated_elements += 1

        affected_aids = set(activity_ids)
        if element_ids:
            # Batch lookup distinct activity_ids in chunks of 500 to avoid SQLite parameter limit
            for i in range(0, len(element_ids), 500):
                chunk = element_ids[i:i+500]
                placeholders = ",".join(["%s"] * len(chunk))
                cur.execute(f"SELECT DISTINCT activity_id FROM elements WHERE id IN ({placeholders})", chunk)
                for r in cur.fetchall():
                    if r[0]:
                        affected_aids.add(r[0])

        for aid in affected_aids:
            cur.execute("""
                SELECT MIN(p.actual_start), MAX(p.actual_finish), AVG(COALESCE(p.pct_physical, 0)), AVG(p.remaining_d)
                FROM elements e
                LEFT JOIN progress p ON p.element_id = e.id
                WHERE e.activity_id = %s
            """, [aid])
            agg = cur.fetchone()
            act_s = body.get("actual_start") or (agg[0] if agg else None)
            act_f = body.get("actual_finish") or (agg[1] if agg else None)
            avg_pct = float(body["pct_physical"]) if body.get("pct_physical") not in [None, ""] else (float(agg[2] or 0) if agg else 0.0)

            cur.execute("SELECT original_duration FROM schedule_activities WHERE activity_id = %s", [aid])
            dur_row = cur.fetchone()
            orig_dur = float(dur_row[0] or 0) if dur_row else 0.0
            rem_d = float(body["remaining_d"]) if body.get("remaining_d") not in [None, ""] else (
                float(agg[3]) if (agg and agg[3] is not None) else round(max(0.0, orig_dur * (1.0 - avg_pct / 100.0)), 1)
            )

            cur.execute("""
                UPDATE schedule_activities
                SET actual_start = COALESCE(%s, actual_start),
                    actual_finish = COALESCE(%s, actual_finish),
                    pct_physical = %s,
                    remaining_d = %s,
                    updated_at = %s,
                    updated_by = %s
                WHERE activity_id = %s
            """, [act_s, act_f, round(avg_pct, 1), round(rem_d, 1), now, by, aid])
            updated_activities += 1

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
