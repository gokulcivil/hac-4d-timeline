import json
from datetime import datetime
from django.shortcuts import render
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.db import connection


def dictfetchall(cursor):
    columns = [col[0] for col in cursor.description]
    return [dict(zip(columns, row)) for row in cursor.fetchall()]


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
    Returns compact Primavera P6 bootstrap payload: 258 WBS nodes and 1,764 structural activities.
    Relationships (4,387) and Resources (3,326) are fetched per-activity via /api/p6/activity-details
    so initial load stays < 1.2 MB (well below Vercel's 4.5 MB serverless response limit).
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

        cur.execute(f"""
            SELECT a.*,
                   COALESCE(w.wbs_name, a.wbs_code) as wbs_name,
                   COALESCE(w.ifc_elements_count, 0) as ifc_elements_count
            FROM schedule_activities a
            LEFT JOIN wbs_nodes w ON w.wbs_code = a.wbs_code
            WHERE {' AND '.join(where_wbs).replace('w.', 'a.')}
            ORDER BY a.floor_order, a.wbs_code, a.bl_start, a.activity_id
        """, params_wbs)
        activities = dictfetchall(cur)

        cur.execute("SELECT value FROM settings WHERE key='data_date'")
        dd_row = cur.fetchone()
        data_date = dd_row[0] if dd_row else "2025-11-24"

        cur.execute("SELECT DISTINCT floor, floor_order FROM wbs_nodes WHERE floor != '' ORDER BY floor_order")
        floors = [r[0] for r in cur.fetchall()]

    return JsonResponse({
        "ok": True,
        "data_date": data_date,
        "floors": floors,
        "wbs_nodes": wbs_nodes,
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


@csrf_exempt
def api_p6_activity_update(request):
    """
    Inline update for an activity from P6 General / Status tabs OR from the 3D Viewer bridge:
    updates dates, durations, physical %, constraints, labor units, calendar, manager, etc.,
    and syncs actual start/finish/%/remaining duration to all linked BIM element-stages.
    """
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
            cur.execute("SELECT * FROM schedule_activities WHERE activity_id = %s", [target_aid])
            rows = dictfetchall(cur)
            if not rows:
                continue
            cur_act = rows[0]

            orig_dur = float(body.get("original_duration") if body.get("original_duration") not in [None, ""] else cur_act["original_duration"] or 0)
            pct = float(body.get("pct_physical") if body.get("pct_physical") not in [None, ""] else cur_act["pct_physical"] or 0)
            pct = max(0.0, min(100.0, pct))
            sched_pct = float(body.get("schedule_pct") if body.get("schedule_pct") not in [None, ""] else pct)

            if body.get("remaining_d") not in [None, ""]:
                rem_d = max(0.0, float(body["remaining_d"]))
            elif "pct_physical" in body:
                rem_d = round(max(0.0, orig_dur * (1.0 - pct / 100.0)), 1)
            else:
                rem_d = float(cur_act["remaining_d"] if cur_act["remaining_d"] is not None else orig_dur)

            act_s = body.get("actual_start") if "actual_start" in body else cur_act["actual_start"]
            act_f = body.get("actual_finish") if "actual_finish" in body else cur_act["actual_finish"]
            if act_s == "":
                act_s = None
            if act_f == "":
                act_f = None

            status_code = "TK_Complete" if (pct >= 100 or act_f) else ("TK_Active" if (pct > 0 or act_s) else "TK_NotStart")
            b_lbr = float(body.get("budgeted_labor_units") if body.get("budgeted_labor_units") not in [None, ""] else cur_act.get("budgeted_labor_units") or 0)
            a_lbr = float(body.get("actual_labor_units") if body.get("actual_labor_units") not in [None, ""] else cur_act.get("actual_labor_units") or 0)
            r_lbr = float(body.get("remaining_labor_units") if body.get("remaining_labor_units") not in [None, ""] else max(0.0, b_lbr - a_lbr))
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
                round(pct, 1),
                round(sched_pct, 1),
                round(rem_d, 1),
                float(body.get("total_float") if body.get("total_float") not in [None, ""] else cur_act.get("total_float") or 0),
                float(body.get("free_float") if body.get("free_float") not in [None, ""] else cur_act.get("free_float") or 0),
                body.get("activity_type", cur_act.get("activity_type") or "Task Dependent"),
                body.get("duration_type", cur_act.get("duration_type") or "Fixed Duration & Units"),
                body.get("complete_pct_type", cur_act.get("complete_pct_type") or "Physical"),
                body.get("calendar_name", cur_act.get("calendar_name") or "Afrexim - 6 Days 01"),
                body.get("responsible_manager", cur_act.get("responsible_manager") or "T-Afrexim Bank"),
                body.get("primary_resource", cur_act.get("primary_resource") or ""),
                status_code,
                body.get("cstr_type", cur_act.get("cstr_type") or "< None >"),
                body.get("cstr_date", cur_act.get("cstr_date")) or None,
                body.get("cstr_type2", cur_act.get("cstr_type2") or "< None >"),
                body.get("cstr_date2", cur_act.get("cstr_date2")) or None,
                body.get("expect_end_date", cur_act.get("expect_end_date")) or None,
                body.get("suspend_date", cur_act.get("suspend_date")) or None,
                body.get("resume_date", cur_act.get("resume_date")) or None,
                round(b_lbr, 2),
                round(a_lbr, 2),
                round(r_lbr, 2),
                ac_lbr,
                now,
                by,
                target_aid,
            ])

            # Sync to linked BIM element-stages in `progress`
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
                total_el_updated += 1

            cur.execute("SELECT * FROM schedule_activities WHERE activity_id = %s", [target_aid])
            updated_acts.append(dictfetchall(cur)[0])

    return JsonResponse({
        "ok": True,
        "updated_activities": updated_acts,
        "updated_elements": total_el_updated,
    })


@csrf_exempt
def api_p6_relationship(request):
    """Assign, update, or remove a Predecessor/Successor relationship in `activity_relationships`."""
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

        # Add new relationship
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
    """Add, update actual/budgeted units, or remove a resource assignment in `activity_resources`."""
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

        # Add new resource assignment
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
    Uploads an updated Primavera P6 .xer file and syncs updated actuals, remaining duration,
    physical % complete, and float for all matching structural activities in the database.
    """
    if request.method != "POST":
        return JsonResponse({"ok": False, "error": "POST required"}, status=405)

    xer_text = ""
    if request.FILES.get("file"):
        xer_text = request.FILES["file"].read().decode("latin1", errors="replace")
    else:
        body = json.loads(request.body.decode("utf-8") or "{}")
        xer_text = body.get("xer_content") or ""

    if not xer_text:
        return JsonResponse({"ok": False, "error": "No XER content uploaded"}, status=400)

    now = datetime.now().isoformat(timespec="seconds")
    updated_count = 0

    with connection.cursor() as cur:
        cur.execute("SELECT activity_id, day_hr_cnt FROM schedule_activities")
        known_acts = {r[0]: (float(r[1] or 10.0)) for r in cur.fetchall()}

        cur_table = None
        fields = []
        for line in xer_text.splitlines():
            if line.startswith("%T\t"):
                cur_table = line.strip().split("\t")[1]
            elif line.startswith("%F\t") and cur_table == "TASK":
                fields = line.strip().split("\t")[1:]
            elif line.startswith("%R\t") and cur_table == "TASK" and fields:
                vals = line.rstrip("\r\n").split("\t")[1:]
                row = dict(zip(fields, vals))
                tcode = (row.get("task_code") or "").strip()
                if tcode not in known_acts:
                    continue
                day_hr = known_acts[tcode]
                pct = float(row.get("phys_complete_pct") or 0.0)
                rem_d = round(float(row.get("remain_drtn_hr_cnt") or 0.0) / day_hr, 1)
                tf_d = round(float(row.get("total_float_hr_cnt") or 0.0) / day_hr, 1)
                ff_d = round(float(row.get("free_float_hr_cnt") or 0.0) / day_hr, 1)
                act_s = (row.get("act_start_date") or "")[:10] or None
                act_f = (row.get("act_end_date") or "")[:10] or None
                status_code = row.get("status_code") or ("TK_Complete" if pct >= 100 else ("TK_Active" if pct > 0 else "TK_NotStart"))

                cur.execute("""
                    UPDATE schedule_activities
                    SET pct_physical = %s,
                        schedule_pct = %s,
                        remaining_d = %s,
                        total_float = %s,
                        free_float = %s,
                        actual_start = COALESCE(%s, actual_start),
                        actual_finish = COALESCE(%s, actual_finish),
                        status_code = %s,
                        updated_at = %s,
                        updated_by = 'xer_import'
                    WHERE activity_id = %s
                """, [pct, pct, rem_d, tf_d, ff_d, act_s, act_f, status_code, now, tcode])
                updated_count += 1

    return JsonResponse({
        "ok": True,
        "updated_activities": updated_count,
    })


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
            status_code = "TK_Complete" if (avg_pct >= 100 or act_f) else ("TK_Active" if (avg_pct > 0 or act_s) else "TK_NotStart")

            cur.execute("""
                UPDATE schedule_activities
                SET actual_start = COALESCE(%s, actual_start),
                    actual_finish = COALESCE(%s, actual_finish),
                    pct_physical = %s,
                    schedule_pct = %s,
                    remaining_d = %s,
                    status_code = %s,
                    updated_at = %s,
                    updated_by = %s
                WHERE activity_id = %s
            """, [act_s, act_f, round(avg_pct, 1), round(avg_pct, 1), round(rem_d, 1), status_code, now, by, aid])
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
