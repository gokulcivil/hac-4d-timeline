import datetime as dt
import os
import re
from pathlib import Path

import openpyxl
from django.conf import settings
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

SCURVE_EXCEL_PATH = Path(settings.BASE_DIR) / "data" / "scurve_progress.xlsx"

ZONE_MAP = {
    "Project": "Project",
    "OR 7": "OR7",
    "OR7": "OR7",
    "Block A": "BA",
    "BA": "BA",
    "Block B": "BB",
    "BB": "BB",
    "Block C": "BC",
    "BC": "BC",
    "SV 1": "SV1",
    "SV1": "SV1",
    "SV 2": "SV2",
    "SV2": "SV2",
    "SV 3": "SV3",
    "SV3": "SV3",
    "SV 4": "SV4",
    "SV4": "SV4",
    "SV 5": "SV5",
    "SV5": "SV5",
    "SV 6": "SV6",
    "SV6": "SV6",
}

ALL_ZONE_KEYS = ["Project", "OR7", "BA", "BB", "BC", "SV1", "SV2", "SV3", "SV4", "SV5", "SV6"]
BASELINE_PRIORITY = ["Baseline R3", "Baseline R2"]


def _to_iso_date(val):
    if isinstance(val, dt.datetime):
        return val.date().isoformat()
    if isinstance(val, dt.date):
        return val.isoformat()
    s = str(val or "").strip()
    if not s:
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%Y-%m-%d %H:%M:%S"):
        try:
            return dt.datetime.strptime(s[:19], fmt).date().isoformat()
        except ValueError:
            pass
    return s[:10] if len(s) >= 10 else None


def _round4(val):
    try:
        return round(float(val or 0.0), 4)
    except (TypeError, ValueError):
        return 0.0


def parse_scurve_workbook(xlsx_path: Path) -> dict:
    wb = openpyxl.load_workbook(xlsx_path, data_only=True)

    # 1. Weightage sheet
    weight = {}
    if "Weightage" in wb.sheetnames:
        ws_w = wb["Weightage"]
        rows_w = list(ws_w.iter_rows(values_only=True))
        start_idx, col_z, col_w = 0, 0, 1
        for i, row in enumerate(rows_w[:10]):
            vals = [str(x or "").strip().lower() for x in row]
            zi = next((idx for idx, x in enumerate(vals) if x in ("zones", "zone")), -1)
            wi = next((idx for idx, x in enumerate(vals) if x in ("weightage", "weight")), -1)
            if zi != -1 and wi != -1:
                start_idx, col_z, col_w = i + 1, zi, wi
                break
        for row in rows_w[start_idx:]:
            if len(row) <= max(col_z, col_w) or row[col_z] is None:
                continue
            z_raw = str(row[col_z]).strip()
            z_key = ZONE_MAP.get(z_raw, z_raw)
            try:
                weight[z_key] = _round4(float(row[col_w]) * 100.0)
            except (TypeError, ValueError):
                pass

    # 2. WeeklyProgressData (long or wide format; Forecast-TBD is ignored)
    if "WeeklyProgressData" not in wb.sheetnames:
        raise ValueError('Sheet "WeeklyProgressData" not found in workbook.')

    ws_p = wb["WeeklyProgressData"]
    wpd_rows = [r for r in ws_p.iter_rows(values_only=True) if r and any(c is not None for c in r)]
    if len(wpd_rows) < 2:
        raise ValueError('"WeeklyProgressData" sheet has no data rows.')

    headers = [str(h or "").strip() for h in wpd_rows[0]]

    def _find_col(pattern):
        rx = re.compile(pattern, re.I)
        return next((idx for idx, h in enumerate(headers) if rx.search(h)), -1)

    col_week_end = _find_col(r"week\s*end")
    col_sched_type = _find_col(r"schedule\s*type")
    col_zone = _find_col(r"^zone")
    col_weekly = _find_col(r"^weekly$")
    col_cum = _find_col(r"^cumulative$")

    col_plan = _find_col(r"^plan$")
    col_cum_plan = _find_col(r"cum(ulative)?\s*plan")
    col_actual = _find_col(r"^actual$")
    col_cum_actual = _find_col(r"cum(ulative)?\s*actual")

    is_long = col_sched_type != -1 and col_weekly != -1 and col_cum != -1
    is_wide = col_plan != -1 and col_actual != -1
    if not is_long and not is_wide:
        raise ValueError('Unrecognized layout in "WeeklyProgressData" (needs "Schedule Type" or Plan/Actual columns).')

    actuals_map = {}
    baselines_map = {}
    all_dates = set()
    all_zones = set(ALL_ZONE_KEYS)

    if is_long:
        for row in wpd_rows[1:]:
            if len(row) <= max(col_week_end, col_zone, col_sched_type, col_weekly, col_cum):
                continue
            if row[col_week_end] is None or row[col_zone] is None:
                continue
            d_str = _to_iso_date(row[col_week_end])
            if not d_str:
                continue
            z_raw = str(row[col_zone]).strip()
            z_key = ZONE_MAP.get(z_raw, z_raw)
            stype = str(row[col_sched_type] or "").strip()
            if not stype or stype.lower() == "forecast":
                continue
            wk = float(row[col_weekly] or 0.0)
            cum = float(row[col_cum] or 0.0)
            all_dates.add(d_str)
            all_zones.add(z_key)
            if stype.lower() == "actual":
                actuals_map.setdefault(z_key, {})[d_str] = (wk, cum)
            else:
                baselines_map.setdefault(z_key, {}).setdefault(stype, {})[d_str] = (wk, cum)
    else:
        for row in wpd_rows[1:]:
            if len(row) <= max(col_week_end, col_zone, col_plan, col_actual):
                continue
            if row[col_week_end] is None or row[col_zone] is None:
                continue
            d_str = _to_iso_date(row[col_week_end])
            if not d_str:
                continue
            z_raw = str(row[col_zone]).strip()
            z_key = ZONE_MAP.get(z_raw, z_raw)
            all_dates.add(d_str)
            all_zones.add(z_key)
            aw = float(row[col_actual] or 0.0)
            ac = float((row[col_cum_actual] if col_cum_actual != -1 else row[col_actual]) or 0.0)
            pw = float(row[col_plan] or 0.0)
            pc = float((row[col_cum_plan] if col_cum_plan != -1 else row[col_plan]) or 0.0)
            actuals_map.setdefault(z_key, {})[d_str] = (aw, ac)
            baselines_map.setdefault(z_key, {}).setdefault("Plan", {})[d_str] = (pw, pc)

    sorted_dates = sorted(all_dates)
    series = {}
    reference_baselines = {}

    for z_key in all_zones:
        zone_bl = baselines_map.get(z_key, {})
        avail_types = list(zone_bl.keys())
        chosen_type = next((bp for bp in BASELINE_PRIORITY if bp in avail_types), None)
        if not chosen_type and avail_types:
            chosen_type = avail_types[0]

        chosen_map = zone_bl.get(chosen_type, {}) if chosen_type else {}
        act_map = actuals_map.get(z_key, {})

        series[z_key] = [
            {
                "d": d_str,
                "p": _round4(chosen_map.get(d_str, (0.0, 0.0))[0] * 100.0),
                "cp": _round4(chosen_map.get(d_str, (0.0, 0.0))[1] * 100.0),
                "a": _round4(act_map.get(d_str, (0.0, 0.0))[0] * 100.0),
                "ca": _round4(act_map.get(d_str, (0.0, 0.0))[1] * 100.0),
            }
            for d_str in sorted_dates
        ]

        other_types = [t for t in avail_types if t != chosen_type]
        if other_types:
            reference_baselines[z_key] = {
                t: [
                    {"d": d_str, "cp": _round4(zone_bl[t][d_str][1] * 100.0)}
                    for d_str in sorted_dates
                    if d_str in zone_bl[t]
                ]
                for t in other_types
            }

    proj_series = series.get("Project", [])
    asof = next((r["d"] for r in reversed(proj_series) if r["ca"] > 0), None)
    if not asof and proj_series:
        asof = proj_series[0]["d"]

    summary = {}
    for z_key, rows in series.items():
        match = next((r for r in rows if r["d"] == asof), None)
        if match:
            summary[z_key] = {
                "plan": match["cp"],
                "actual": match["ca"],
                "variance": _round4(match["ca"] - match["cp"]),
            }
        else:
            summary[z_key] = {"plan": 0.0, "actual": 0.0, "variance": 0.0}

    return {
        "meta": {
            "asof": asof or "",
            "start": sorted_dates[0] if sorted_dates else "",
            "end": sorted_dates[-1] if sorted_dates else "",
            "projectName": "Afreximbank HQ Project",
            "projectCode": "1319",
            "plot": "OR7 and Villas",
        },
        "weight": weight,
        "summary": summary,
        "series": series,
        "referenceBaselines": reference_baselines,
    }


def scurve_page(request):
    return render(request, "scurve_app/scurve.html", {"active_app": "scurve"})


@require_GET
def api_scurve_data(request):
    if not SCURVE_EXCEL_PATH.exists():
        return JsonResponse({"ok": True, "data": None})
    try:
        data = parse_scurve_workbook(SCURVE_EXCEL_PATH)
        mtime = dt.datetime.fromtimestamp(SCURVE_EXCEL_PATH.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
        return JsonResponse({"ok": True, "data": data, "filename": SCURVE_EXCEL_PATH.name, "updated_at": mtime})
    except Exception as exc:
        return JsonResponse({"ok": False, "error": f"Failed to parse S-Curve Excel: {exc}"}, status=500)


@csrf_exempt
@require_POST
def api_scurve_upload_excel(request):
    f = request.FILES.get("file")
    if not f:
        return JsonResponse({"ok": False, "error": "No Excel file uploaded."}, status=400)
    if not f.name.lower().endswith((".xlsx", ".xlsm")):
        return JsonResponse({"ok": False, "error": "Please upload a valid .xlsx Excel workbook."}, status=400)

    os.makedirs(SCURVE_EXCEL_PATH.parent, exist_ok=True)
    tmp_path = SCURVE_EXCEL_PATH.with_suffix(".tmp.xlsx")
    with open(tmp_path, "wb") as out:
        for chunk in f.chunks():
            out.write(chunk)

    try:
        data = parse_scurve_workbook(tmp_path)
        os.replace(tmp_path, SCURVE_EXCEL_PATH)
        mtime = dt.datetime.fromtimestamp(SCURVE_EXCEL_PATH.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
        return JsonResponse({"ok": True, "data": data, "filename": f.name, "updated_at": mtime})
    except Exception as exc:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        return JsonResponse({"ok": False, "error": f"Invalid S-Curve workbook structure: {exc}"}, status=400)
