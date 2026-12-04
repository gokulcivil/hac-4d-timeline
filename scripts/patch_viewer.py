#!/usr/bin/env python3
r"""
patch_viewer.py - Generates `static/viewer/lean_viewer_view.html` from
`D:\HAC\Programmes\34.timeline\Combined\Structural\output\web\SSC_Combined_lean_viewer_view.html`
with:
1. Full preservation of the white floating bottom bar (`#bar`) features.
2. Clean WBS Section in `#right` Element Table showing ONLY `WBS ID`, `WBS Name`, and `WBS Path`.
3. Upgraded P6 Activity Progress editor in `#right` with `Planned Qty` + editable `Actual Qty`,
   `⬇ Export Elements & Progress (.xlsx)`, and `⬆ Import Excel (.xlsx)`.
4. Synchronized Dual-Camera Split Compare mode (`Baseline R3` vs `Updated P6 XER Actual`)
   and Suite Light/Dark Theme sync.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DJANGO_ROOT = os.path.abspath(os.path.join(HERE, ".."))
PROJECT_ROOT = os.path.abspath(os.path.join(DJANGO_ROOT, ".."))
LEAN_VIEWER_VIEW = os.path.join(
    PROJECT_ROOT, "Combined", "Structural", "output", "web", "SSC_Combined_lean_viewer_view.html"
)
OUT_STATIC = os.path.join(DJANGO_ROOT, "static", "viewer", "lean_viewer_view.html")

LEAN_HOOK_TARGET = b'j(),Zt(),cn(),We(),ni(),gn(),requestAnimationFrame(qp)'
LEAN_HOOK_REPLACEMENT = (
    b'j(),Zt(),cn(),We(),ni(),gn(),'
    b'(window.__lean_tracker={els:d,visEls:h,selSet:vt,selectIdx:de,setColor:De,resetColors:cn,'
    b'colorAttr:P.attributes.color,ghost:jt,rebuildDraw:We,dirty:Nt,fitBox:function(bx){Jt(bx,ce.iso)},'
    b'selBox:Kt,wbsOf:F,wbsPickSet:dn,wbsHighlightSet:te,wbsNodes:gt,wbsMap:T,applyWbsPick:Co,hideSet:ue,isoSet:function(s){_e=s;We()},'
    b'getCam:function(){return {p:dt.position.toArray(),t:Q.target.toArray()}},'
    b'setCam:function(p,t){try{dt.position.fromArray(p);Q.target.fromArray(t);Q.update();Nt()}catch(e){}},'
    b'controls:Q,'
    b'setTheme:function(mode){try{var idx=H.findIndex(function(x){return mode==="light"?/light|day|white|bright/i.test(x.n):/dark|night/i.test(x.n)});if(idx<0)idx=(mode==="light"&&H.length>1)?1:0;xt(idx)}catch(e){}},'
    b'notifyParent:function(){try{if(window.__lean_suppress)return;var g=[],w=[];vt.forEach(function(idx){if(d[idx]){if(d[idx].guid)g.push(d[idx].guid);var wc=F(d[idx]);if(wc&&w.indexOf(wc)<0)w.push(wc)}});'
    b'window.onViewerSelectionChanged&&window.onViewerSelectionChanged(g,w);'
    b'if(g.length)window.parent.postMessage({type:"tracker:select",globalIds:g,wbsCodes:w},"*")}catch(e){}}},'
    b'window.parent.postMessage({type:"tracker:ready",viewer:"lean",elements:h.length},"*")),'
    b'requestAnimationFrame(qp)'
)

# Direct source-level patches so the Element WBS table natively renders ONLY WBS ID, WBS Name, WBS Path
# (eliminating Trade, Plot, Block/Villa, Floor, Part, Work Package, Row Type, Structural Element, Sequence No, Block, Storey, Z min/max)
WBS_FIELDS_TARGET = (
    b'let ot=[["WBS ID","code"],["Trade","trade"],["Plot","plot"],["Block/Villa","blk"],'
    b'["Block/Villa Name","blkName"],["Floor","floor"],["Part","part"],["Work Package","wp"],'
    b'["Row Type","rowType"],["Structural Element","el"],["Sequence No","seq"]]'
)
WBS_FIELDS_REPLACEMENT = b'let ot=[["WBS ID","code"],["WBS Name","name"],["WBS Path","path"]]'

TAIL_ROWS_TARGET = (
    b'${at?ss(N):""}${Oe("Block",N.blk)}${Oe("Storey",N.storey)}'
    b'${Oe("Z min / max (m)",`${(N.zmin??0).toFixed(2)} / ${(N.zmax??0).toFixed(2)}`)}'
)
TAIL_ROWS_REPLACEMENT = b'${at?ss(N):""}'

# Reduce 3D Zone-ID label sprite sizes proportionally (~42% of original world scale for clean legibility)
ZONE_LABEL_TARGET = (
    b'ae.font="bold 34px sans-serif",ae.textAlign="center",ae.textBaseline="middle",ae.lineWidth=7,'
    b'ae.strokeStyle="rgba(0,0,0,0.85)",ae.lineJoin="round",ae.strokeText(Mt,256,32),'
    b'ae.fillStyle="#"+kt.getHexString(),ae.fillText(Mt,256,32);'
    b'let oe=new zs(new fs({map:new Er(zt),depthTest:!1,transparent:!0})),ve=Ct*.02;'
)
ZONE_LABEL_REPLACEMENT = (
    b'ae.font="bold 26px sans-serif",ae.textAlign="center",ae.textBaseline="middle",ae.lineWidth=5,'
    b'ae.strokeStyle="rgba(0,0,0,0.85)",ae.lineJoin="round",ae.strokeText(Mt,256,32),'
    b'ae.fillStyle="#"+kt.getHexString(),ae.fillText(Mt,256,32);'
    b'let oe=new zs(new fs({map:new Er(zt),depthTest:!1,transparent:!0})),ve=Ct*.0085;'
)

DYN_STYLES = """
<style>
  #right { width: 355px !important; max-height: calc(100vh - 76px) !important; overflow-y: auto !important; }
  .p6-dyn-box {
    margin-top: 10px;
    padding-top: 8px;
    border-top: 1px solid #2b3340;
    font-size: 11.5px;
  }
  .p6-dyn-box h4 {
    margin: 0 0 6px;
    font-size: 11.5px;
    color: #60a5fa;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    display: flex;
    justify-content: space-between;
    align-items: center;
  }
  .p6-dyn-grid {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 6px;
    margin-top: 6px;
  }
  .p6-dyn-grid label {
    display: flex;
    flex-direction: column;
    gap: 2px;
    color: #93a0b2;
    font-size: 10.5px;
  }
  .p6-dyn-grid input, .p6-dyn-box select {
    background: #10141a;
    color: #e6eaf0;
    border: 1px solid #2b3340;
    border-radius: 5px;
    padding: 4px 6px;
    font-size: 11.5px;
    width: 100%;
    box-sizing: border-box;
  }
  .p6-dyn-grid input[readonly] {
    opacity: 0.72;
  }
  .p6-save-btn {
    margin-top: 8px;
    width: 100%;
    background: #2563eb !important;
    border: 1px solid #3b82f6 !important;
    color: #fff !important;
    font-weight: 600 !important;
    padding: 6px 10px !important;
    border-radius: 5px;
    cursor: pointer;
  }
  .p6-save-btn:hover { background: #1d4ed8 !important; }
  .p6-xl-row {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 6px;
    margin-top: 6px;
  }
  .p6-xl-btn {
    background: #15803d !important;
    border: 1px solid #22c55e !important;
    color: #fff !important;
    font-weight: 600 !important;
    padding: 5px 6px !important;
    font-size: 10.5px !important;
    border-radius: 5px;
    cursor: pointer;
    text-align: center;
  }
  .p6-xl-btn.imp {
    background: #0f766e !important;
    border-color: #14b8a6 !important;
  }
  .p6-xl-btn:hover { filter: brightness(1.12); }
  .p6-jump-row {
    display: flex;
    gap: 6px;
    margin-top: 6px;
  }
  .p6-jump-row a {
    flex: 1;
    text-align: center;
    padding: 4px 6px;
    border-radius: 5px;
    background: #222a37;
    color: #93c5fd;
    text-decoration: none;
    font-size: 11px;
    border: 1px solid #2b3340;
  }
  .p6-jump-row a:hover { background: #2b3a55; color: #fff; }
  .wbs-clean-val {
    word-break: break-word;
    line-height: 1.3;
  }
  :root[data-theme="light"] .p6-dyn-box { border-top-color: #cbd5e1; }
  :root[data-theme="light"] .p6-dyn-box h4 { color: #1d4ed8; }
  :root[data-theme="light"] .p6-dyn-grid label { color: #475569; }
  :root[data-theme="light"] .p6-dyn-grid input,
  :root[data-theme="light"] .p6-dyn-box select {
    background: #ffffff;
    color: #0f172a;
    border-color: #cbd5e1;
  }
  :root[data-theme="light"] .p6-jump-row a {
    background: #e2e8f0;
    color: #1d4ed8;
    border-color: #cbd5e1;
  }
  #cmpRoleBadge {
    position: fixed;
    top: 10px;
    left: 50%;
    transform: translateX(-50%);
    z-index: 99990;
    display: none;
    padding: 5px 12px;
    border-radius: 6px;
    font: 700 11.5px/1.2 "Segoe UI", system-ui, sans-serif;
    letter-spacing: 0.04em;
    color: #fff;
    box-shadow: 0 3px 12px rgba(0,0,0,0.4);
    pointer-events: none;
    white-space: nowrap;
  }
  #cmpRoleBadge.bl { background: rgba(30, 58, 138, 0.94); border: 1px solid #60a5fa; }
  #cmpRoleBadge.act { background: rgba(15, 118, 110, 0.94); border: 1px solid #2dd4bf; }
  #cmpLegendBox {
    position: fixed;
    bottom: 68px;
    left: 14px;
    z-index: 99990;
    display: none;
    min-width: 215px;
    padding: 8px 10px;
    border-radius: 7px;
    background: rgba(15, 23, 42, 0.92);
    border: 1px solid #334155;
    color: #e2e8f0;
    font: 11px/1.45 "Segoe UI", system-ui, sans-serif;
    box-shadow: 0 4px 16px rgba(0,0,0,0.38);
    backdrop-filter: blur(6px);
  }
  :root[data-theme="light"] #cmpLegendBox {
    background: rgba(255, 255, 255, 0.95);
    border-color: #cbd5e1;
    color: #0f172a;
  }
  .cmp-leg-hdr {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    font-weight: 700;
    font-size: 11px;
    padding-bottom: 4px;
    margin-bottom: 4px;
    border-bottom: 1px solid rgba(148,163,184,0.3);
  }
  .cmp-leg-btn {
    border: 1px solid #3b82f6;
    background: #1e3a8a;
    color: #fff;
    border-radius: 4px;
    padding: 1px 6px;
    font-size: 10px;
    font-weight: 600;
    cursor: pointer;
  }
  .cmp-leg-btn.on { background: #15803d; border-color: #22c55e; }
  .cmp-leg-close {
    border: 0;
    background: transparent;
    color: inherit;
    opacity: 0.7;
    cursor: pointer;
    font-size: 12px;
    padding: 0 3px;
  }
  .cmp-leg-row {
    display: flex;
    align-items: center;
    gap: 6px;
    padding: 1px 0;
  }
  .cmp-leg-row em {
    margin-left: auto;
    font-style: normal;
    font-family: ui-monospace, Consolas, monospace;
    font-size: 10.5px;
    opacity: 0.85;
  }
  .cmp-dot { display:inline-block; width:10px; height:10px; border-radius:2px; flex:none; }
  #cmpLegendReopen {
    position: fixed;
    bottom: 68px;
    left: 14px;
    z-index: 99989;
    display: none;
    padding: 4px 9px;
    border-radius: 6px;
    background: rgba(15, 23, 42, 0.90);
    border: 1px solid #3b82f6;
    color: #fff;
    font: 600 11px "Segoe UI", system-ui, sans-serif;
    cursor: pointer;
  }
  .ts-pill {
    display: inline-block;
    padding: 1px 6px;
    border-radius: 4px;
    font-size: 10px;
    font-weight: 700;
    color: #fff;
  }
  .ts-pill.done { background: #16a34a; }
  .ts-pill.active { background: #d97706; }
  .ts-pill.forecast { background: #0284c7; }
  .ts-pill.none { background: #dc2626; }
</style>
""".encode("utf-8")

BRIDGE = r"""
<div id="cmpRoleBadge"></div>
<button id="cmpLegendReopen" type="button" title="Show Traffic Signal Color Legend">🚦 Legend</button>
<div id="cmpLegendBox">
  <div class="cmp-leg-hdr">
    <span id="cmpLegTitle">🚦 Traffic Signal Status</span>
    <span style="display:inline-flex;gap:4px;align-items:center">
      <button id="cmpLegCloseBtn" type="button" class="cmp-leg-close" title="Hide Legend">✕</button>
    </span>
  </div>
  <div class="cmp-leg-row"><span class="cmp-dot" style="background:#22c55e"></span><span>Completed</span><em id="tsCntDone">0</em></div>
  <div class="cmp-leg-row"><span class="cmp-dot" style="background:#f59e0b"></span><span>In Progress / Active</span><em id="tsCntActive">0</em></div>
  <div class="cmp-leg-row"><span class="cmp-dot" style="background:#ef4444"></span><span>Not Started</span><em id="tsCntNone">0</em></div>
</div>
<script>
(function(){
  var params = new URLSearchParams(window.location.search);
  var compareRole = params.get('compare') || ''; // 'baseline' | 'actual' | 'schedule' | ''
  var isDockMode = params.get('dock') === '1';
  var compareSlot = params.get('slot') || (compareRole === 'baseline' ? 'baseline' : 'active');
  var compareDate = params.get('date') || '2026-11-30';
  var compareHideUnstarted = params.get('hide_unstarted') !== '0';
  var viewerActiveSlot = 'active';

  var guidIndexMap = null;
  function getGuidMap(L){
    if(guidIndexMap) return guidIndexMap;
    guidIndexMap = new Map();
    for(var i=0; i<L.visEls.length; i++){
      var e = L.visEls[i];
      for(var k=0; k<2; k++){
        var g = k === 0 ? e.guid : e.pguid;
        if(!g) continue;
        var arr = guidIndexMap.get(g);
        if(!arr){ arr = []; guidIndexMap.set(g, arr); }
        arr.push(e.i);
      }
    }
    return guidIndexMap;
  }

  /* ---------- 1. Clean WBS Section in #right (ONLY WBS ID, WBS Name, WBS Path) ---------- */
  var STRIP_LABELS = new Set([
    'trade', 'plot', 'block/villa', 'block/villa name', 'floor', 'part',
    'work package', 'row type', 'structural element', 'sequence no',
    'block', 'storey', 'z min / max (m)'
  ]);
  var wbsInfoCache = {};
  var lastSelectedGuids = [];
  var lastSelectedWbs = '';
  var currentActiveActId = params.get('act') || '';

  async function fetchWbsInfo(wcode, forceRefresh, slotOverride){
    if(!wcode) return null;
    var sl = slotOverride || viewerActiveSlot || 'active';
    var cacheKey = wcode + '::' + sl;
    if(!forceRefresh && wbsInfoCache[cacheKey]) return wbsInfoCache[cacheKey];
    try{
      var r = await fetch('/api/wbs/info?wbs_code=' + encodeURIComponent(wcode) + '&slot=' + encodeURIComponent(sl) + '&_ts=' + Date.now());
      var d = await r.json();
      if(d && d.ok){
        wbsInfoCache[cacheKey] = d;
        return d;
      }
    }catch(e){}
    return null;
  }

  function cleanRightWbsTable(wbsMeta){
    var rightEl = document.getElementById('right');
    if(!rightEl) return;
    var tbl = rightEl.querySelector('table');
    if(!tbl) return;

    if(wbsMeta && wbsMeta.wbs_code && window.__lean_tracker && window.__lean_tracker.wbsMap){
      var rec = window.__lean_tracker.wbsMap[wbsMeta.wbs_code];
      if(rec){
        if(wbsMeta.wbs_name) rec.name = wbsMeta.wbs_name;
        if(wbsMeta.wbs_path) rec.path = wbsMeta.wbs_path;
      }
    }

    var wbsIdRow = null, wbsNameRow = null, wbsPathRow = null;
    var rows = Array.prototype.slice.call(tbl.querySelectorAll('tr'));
    rows.forEach(function(tr){
      var tds = tr.querySelectorAll('td, th');
      if(!tds.length) return;
      var lbl = (tds[0].textContent || '').trim().toLowerCase();
      if(STRIP_LABELS.has(lbl)){
        tr.remove();
        return;
      }
      if(lbl === 'wbs id') wbsIdRow = tr;
      else if(lbl === 'wbs name') wbsNameRow = tr;
      else if(lbl === 'wbs path') wbsPathRow = tr;
    });

    if(wbsMeta){
      var nm = wbsMeta.wbs_name || '\u2014';
      var pt = wbsMeta.wbs_path || wbsMeta.wbs_code || '\u2014';
      if(wbsNameRow && wbsNameRow.cells[1]){
        wbsNameRow.cells[1].className = 'wbs-clean-val';
        wbsNameRow.cells[1].textContent = nm;
      } else if(wbsIdRow){
        var nameTr = document.createElement('tr');
        nameTr.innerHTML = '<td>WBS Name</td><td class="wbs-clean-val">' + escHtml(nm) + '</td>';
        wbsIdRow.insertAdjacentElement('afterend', nameTr);
        wbsNameRow = nameTr;
      }
      if(wbsPathRow && wbsPathRow.cells[1]){
        wbsPathRow.cells[1].className = 'wbs-clean-val';
        wbsPathRow.cells[1].style.fontSize = '10.5px';
        wbsPathRow.cells[1].textContent = pt;
      } else if(wbsNameRow || wbsIdRow){
        var pathTr = document.createElement('tr');
        pathTr.innerHTML = '<td>WBS Path</td><td class="wbs-clean-val" style="font-size:10.5px;opacity:.92">' + escHtml(pt) + '</td>';
        (wbsNameRow || wbsIdRow).insertAdjacentElement('afterend', pathTr);
      }
    }
  }

  function escHtml(s){
    return String(s == null ? '' : s).replace(/[&<>"]/g, function(c){
      return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c];
    });
  }

  // Observe #right mutations (subtree:true) so every element click immediately populates WBS Name & WBS Path
  var rightObserver = null;
  var rightObsBusy = false;
  function installRightObserver(){
    var rightEl = document.getElementById('right');
    if(!rightEl || rightObserver) return;
    rightObserver = new MutationObserver(function(){
      if(rightObsBusy) return;
      var tbl = rightEl.querySelector('table');
      if(!tbl) return;
      var rows = Array.prototype.slice.call(tbl.querySelectorAll('tr'));
      var foundWbsCode = '';
      var needsPath = false;
      rightObsBusy = true;
      try{
        rows.forEach(function(tr){
          var tds = tr.querySelectorAll('td, th');
          if(!tds.length) return;
          var lbl = (tds[0].textContent || '').trim().toLowerCase();
          if(STRIP_LABELS.has(lbl)) tr.remove();
          else if(lbl === 'wbs id' && tds[1]) foundWbsCode = (tds[1].textContent || '').trim();
          else if(lbl === 'wbs path' && tds[1]){
            var curP = (tds[1].textContent || '').trim();
            if(!curP || curP === '\u2014') needsPath = true;
          }
        });
      }finally{
        rightObsBusy = false;
      }
      if(foundWbsCode && foundWbsCode !== '\u2014' && needsPath){
        fetchWbsInfo(foundWbsCode, false).then(function(info){
          if(info && info.wbs){
            rightObsBusy = true;
            try{ cleanRightWbsTable(info.wbs); }finally{ rightObsBusy = false; }
          }
        });
      }
    });
    rightObserver.observe(rightEl, {childList: true, subtree: true});
  }
  installRightObserver();

  /* ---------- 2. Upgraded P6 Activity Progress Editor + Actual Qty + Excel Export/Import ---------- */
  window.onViewerSelectionChanged = async function(guids, wbsCodes){
    var rightEl = document.getElementById('right');
    if(!rightEl || rightEl.style.display === 'none') return;
    lastSelectedGuids = guids || [];
    var wcode = (wbsCodes && wbsCodes[0]) || '';
    lastSelectedWbs = wcode;
    if(!wcode) return;

    var existingBox = document.getElementById('p6DynBox');
    if(!existingBox){
      existingBox = document.createElement('div');
      existingBox.id = 'p6DynBox';
      existingBox.className = 'p6-dyn-box';
      rightEl.appendChild(existingBox);
    }
    existingBox.innerHTML = '<h4><span>📋 P6 Activity Progress</span><small>' + escHtml(wcode.split('.').slice(-2).join('.')) + '</small></h4><div style="color:#93a0b2">Loading WBS &amp; P6 activities…</div>';

    var info = await fetchWbsInfo(wcode, true);
    if(info && info.wbs){
      cleanRightWbsTable(info.wbs);
    }
    var acts = (info && info.activities) || [];
    if(!acts.length){
      existingBox.innerHTML = '<h4>📋 P6 Activity Progress</h4><div style="color:#93a0b2">No linked P6 stage activities for this WBS.</div>';
      return;
    }
    var selAct = acts.find(function(a){ return a.activity_id === currentActiveActId; }) || acts[0];
    renderDynEditor(existingBox, wcode, acts, selAct, info);
  };

  function fmtPct2(v){
    var n = Number(v || 0);
    return (isFinite(n) ? n : 0).toFixed(2);
  }

  function actTrafficBadge(a, ddStr){
    var pct = Number(a.pct_physical || 0);
    var st = a.status_code || '';
    if(st === 'TK_Complete' || pct >= 100 || a.actual_finish){
      return '<span class="ts-pill done">Completed</span>';
    }
    if(st === 'TK_Active' || pct > 0 || a.actual_start){
      return '<span class="ts-pill active">In Progress</span>';
    }
    return '<span class="ts-pill none">Not Started</span>';
  }

  function renderDynEditor(container, wcode, acts, selAct, info){
    var ddStr = (info && info.data_date) || '2026-11-30';
    var snaps = (info && info.snapshots) || [];
    var slotOpts = '<option value="active"' + (viewerActiveSlot === 'active' ? ' selected' : '') + '>Live Active (' + escHtml((info && info.slot_name) || 'Updated XER') + ')</option>' +
      '<option value="baseline"' + (viewerActiveSlot === 'baseline' ? ' selected' : '') + '>Baseline R.03 (Original)</option>' +
      snaps.map(function(s){
        var v = String(s.slot);
        return '<option value="' + v + '"' + (viewerActiveSlot === v ? ' selected' : '') + '>' + escHtml(s.name) + '</option>';
      }).join('');

    var opts = acts.map(function(a){
      var s = a.activity_id === selAct.activity_id ? 'selected' : '';
      return '<option value="' + escHtml(a.activity_id) + '" ' + s + '>[' + escHtml(a.stage_code) + '] ' + escHtml(a.activity_id) + ' — ' + escHtml(a.activity_name) + ' (' + fmtPct2(a.pct_physical) + '%)</option>';
    }).join('');

    var unit = selAct.qty_unit || 'm3';
    var pQty = Number(selAct.planned_qty || 0);
    var aQty = Number(selAct.actual_qty || 0);
    var origDur = Number(selAct.original_duration || selAct.duration_d || 0);
    var remDur = selAct.remaining_d != null ? Number(selAct.remaining_d) : origDur;

    container.innerHTML =
      '<h4><span>📋 P6 Activity Progress</span>' + actTrafficBadge(selAct, ddStr) + '</h4>' +
      '<div style="display:flex;gap:5px;align-items:center;margin-bottom:5px">' +
        '<select id="p6DynSlotSel" style="flex:1;font-size:10.5px" title="Read P6 Activity Progress from Updated P6 XER Schedule">' + slotOpts + '</select>' +
        '<button type="button" id="p6DynXerBtn" class="cmp-leg-btn" style="padding:4px 7px;white-space:nowrap" title="Upload an Updated P6 .xer file to read &amp; sync progress">📥 XER</button>' +
        '<input type="file" id="p6DynXerFile" accept=".xer" style="display:none">' +
      '</div>' +
      '<div style="font-size:10px;color:#93a0b2;margin-bottom:4px;display:flex;justify-content:space-between">' +
        '<span>Data Date: <b>' + escHtml(ddStr) + '</b></span>' +
        '<span>Sched %: <b>' + fmtPct2(selAct.schedule_pct) + '%</b></span>' +
      '</div>' +
      '<select id="p6DynActSel">' + opts + '</select>' +
      '<div class="p6-dyn-grid">' +
        '<label>Actual Start<input type="date" id="p6DynActS" value="' + escHtml(selAct.actual_start || selAct.bl_start || '') + '"></label>' +
        '<label>Actual Finish<input type="date" id="p6DynActF" value="' + escHtml(selAct.actual_finish || '') + '"></label>' +
        '<label>Physical % Complete<input type="number" id="p6DynPct" min="0" max="100" step="0.01" value="' + fmtPct2(selAct.pct_physical) + '"></label>' +
        '<label>Remaining Dur (d)<input type="number" id="p6DynRem" min="0" step="0.5" value="' + remDur + '"></label>' +
        '<label>Planned Qty (' + escHtml(unit) + ')<input type="number" id="p6DynPQty" readonly value="' + pQty.toFixed(1) + '"></label>' +
        '<label style="color:#60a5fa;font-weight:700">Actual Qty (' + escHtml(unit) + ')<input type="number" id="p6DynAQty" min="0" step="0.5" value="' + aQty.toFixed(1) + '" style="border-color:#3b82f6"></label>' +
      '</div>' +
      '<button class="p6-save-btn" id="p6DynSaveBtn">💾 Save Update to P6 Tracker &amp; 4D DB</button>' +
      '<div class="p6-xl-row">' +
        '<button type="button" class="p6-xl-btn" id="p6DynXlExport" title="Extract selected element data &amp; P6 activity progress to Excel">⬇ Export Elements &amp; Progress (.xlsx)</button>' +
        '<button type="button" class="p6-xl-btn imp" id="p6DynXlImportBtn" title="Import updated Activity Progress &amp; Actual Qty from Excel">⬆ Import Excel (.xlsx)</button>' +
      '</div>' +
      '<input type="file" id="p6DynXlFile" accept=".xlsx" style="display:none">' +
      '<div class="p6-jump-row">' +
        '<a href="/?act=' + encodeURIComponent(selAct.activity_id) + '&wbs=' + encodeURIComponent(wcode) + '" target="_top">📋 Open in P6 Tracker</a>' +
        '<a href="/4d-timeline/?wbs=' + encodeURIComponent(wcode) + '" target="_top">🎬 Open in 4D Timeline</a>' +
      '</div>';

    var slotSelEl = document.getElementById('p6DynSlotSel');
    if(slotSelEl){
      slotSelEl.onchange = async function(ev){
        viewerActiveSlot = ev.target.value || 'active';
        var fresh = await fetchWbsInfo(wcode, true, viewerActiveSlot);
        if(fresh && fresh.activities && fresh.activities.length){
          var nextA = fresh.activities.find(function(a){ return a.activity_id === selAct.activity_id; }) || fresh.activities[0];
          renderDynEditor(container, wcode, fresh.activities, nextA, fresh);
        }
      };
    }

    var xerBtn = document.getElementById('p6DynXerBtn');
    var xerInp = document.getElementById('p6DynXerFile');
    if(xerBtn && xerInp){
      xerBtn.onclick = function(){ xerInp.click(); };
      xerInp.onchange = async function(){
        if(!xerInp.files || !xerInp.files[0]) return;
        xerBtn.textContent = 'Syncing…';
        var fd = new FormData();
        fd.append('file', xerInp.files[0]);
        fd.append('slot', (viewerActiveSlot === '2' || viewerActiveSlot === '3') ? viewerActiveSlot : '1');
        try{
          var resp = await fetch('/api/p6/import-xer', {method:'POST', body:fd});
          var res = await resp.json();
          xerInp.value = '';
          if(res.ok){
            xerBtn.textContent = '✓ ' + (res.data_date || 'OK');
            wbsInfoCache = {};
            viewerActiveSlot = 'active';
            var fresh = await fetchWbsInfo(wcode, true, 'active');
            if(fresh && fresh.activities && fresh.activities.length){
              var nextA = fresh.activities.find(function(a){ return a.activity_id === selAct.activity_id; }) || fresh.activities[0];
              renderDynEditor(container, wcode, fresh.activities, nextA, fresh);
            }
            try{ window.parent.postMessage({type:'viewer:xer_imported', slot:res.slot, data_date:res.data_date}, '*'); }catch(e){}
          } else {
            xerBtn.textContent = 'Error';
          }
        }catch(e){
          xerBtn.textContent = 'Failed';
        }
      };
    }

    document.getElementById('p6DynActSel').onchange = function(ev){
      var nextAct = acts.find(function(a){ return a.activity_id === ev.target.value; }) || acts[0];
      currentActiveActId = nextAct.activity_id;
      renderDynEditor(container, wcode, acts, nextAct, info);
    };

    document.getElementById('p6DynPct').oninput = function(ev){
      var p = Math.max(0, Math.min(100, parseFloat(ev.target.value || '0')));
      document.getElementById('p6DynRem').value = Math.max(0, Math.round(origDur * (1 - p / 100) * 10) / 10);
      if(pQty > 0){
        document.getElementById('p6DynAQty').value = (pQty * p / 100).toFixed(1);
      }
    };

    document.getElementById('p6DynAQty').oninput = function(ev){
      var aq = Math.max(0, parseFloat(ev.target.value || '0'));
      if(pQty > 0){
        var p = Math.max(0, Math.min(100, Math.round((aq / pQty) * 10000) / 100));
        document.getElementById('p6DynPct').value = p.toFixed(2);
        document.getElementById('p6DynRem').value = Math.max(0, Math.round(origDur * (1 - p / 100) * 10) / 10);
      }
    };

    document.getElementById('p6DynSaveBtn').onclick = async function(){
      var btn = document.getElementById('p6DynSaveBtn');
      btn.textContent = 'Saving…';
      var payload = {
        activity_id: selAct.activity_id,
        actual_start: document.getElementById('p6DynActS').value || null,
        actual_finish: document.getElementById('p6DynActF').value || null,
        pct_physical: parseFloat(document.getElementById('p6DynPct').value || '0'),
        actual_qty: parseFloat(document.getElementById('p6DynAQty').value || '0'),
        remaining_d: parseFloat(document.getElementById('p6DynRem').value || '0'),
        updated_by: '3d_viewer'
      };
      try{
        var resp = await fetch('/api/p6/activity', {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify(payload)
        });
        var res = await resp.json();
        if(res.ok){
          selAct.actual_start = payload.actual_start;
          selAct.actual_finish = payload.actual_finish;
          selAct.pct_physical = payload.pct_physical;
          selAct.actual_qty = payload.actual_qty;
          selAct.remaining_d = payload.remaining_d;
          btn.textContent = '✓ Saved (' + res.updated_elements + ' BIM elements synced)';
          try{
            window.parent.postMessage({
              type: 'tracker:activity_updated',
              activity_id: selAct.activity_id,
              wbs_code: wcode,
              payload: payload
            }, '*');
          }catch(e){}
          setTimeout(function(){ btn.textContent = '💾 Save Update to P6 Tracker & 4D DB'; }, 2200);
        }
      }catch(e){
        btn.textContent = 'Save failed';
      }
    };

    document.getElementById('p6DynXlExport').onclick = function(){
      var q = 'include_elements=1&scope=all&wbs=' + encodeURIComponent(wcode);
      if(lastSelectedGuids && lastSelectedGuids.length && lastSelectedGuids.length <= 200){
        q += '&globalIds=' + encodeURIComponent(lastSelectedGuids.join(','));
      }
      window.location.href = '/api/progress/export-excel?' + q;
    };

    var xlFile = document.getElementById('p6DynXlFile');
    document.getElementById('p6DynXlImportBtn').onclick = function(){ xlFile.click(); };
    xlFile.onchange = async function(){
      if(!xlFile.files || !xlFile.files[0]) return;
      var impBtn = document.getElementById('p6DynXlImportBtn');
      impBtn.textContent = 'Importing…';
      var fd = new FormData();
      fd.append('file', xlFile.files[0]);
      try{
        var resp = await fetch('/api/progress/import-excel', {method: 'POST', body: fd});
        var res = await resp.json();
        if(res.ok){
          impBtn.textContent = '✓ Synced ' + res.updated_activities + ' acts';
          delete wbsInfoCache[wcode + '::' + viewerActiveSlot];
          var fresh = await fetchWbsInfo(wcode, true);
          if(fresh && fresh.activities && fresh.activities.length){
            var nextSel = fresh.activities.find(function(a){ return a.activity_id === selAct.activity_id; }) || fresh.activities[0];
            setTimeout(function(){ renderDynEditor(container, wcode, fresh.activities, nextSel, fresh); }, 1200);
          }
          try{ window.parent.postMessage({type:'tracker:excel_imported', updated:res.updated_activities}, '*'); }catch(e){}
        } else {
          impBtn.textContent = 'Import error';
        }
      }catch(e){
        impBtn.textContent = 'Import failed';
      }
    };
  }

  /* ---------- 3. Canvas & WBS List Selection Listeners ---------- */
  var canvasEl = document.getElementById('c');
  if(canvasEl){
    canvasEl.addEventListener('pointerup', function(){
      setTimeout(function(){
        var L = window.__lean_tracker;
        if(L && L.selSet && L.selSet.size > 0) L.notifyParent();
      }, 25);
    });
  }

  var wbsListEl = document.getElementById('wbsList');
  if(wbsListEl){
    wbsListEl.addEventListener('click', function(){
      setTimeout(function(){
        var L = window.__lean_tracker;
        if(!L || !L.wbsPickSet || !L.wbsPickSet.size) return;
        var codes = [];
        L.wbsPickSet.forEach(function(nIdx){
          if(L.wbsNodes[nIdx] && L.wbsNodes[nIdx].code) codes.push(L.wbsNodes[nIdx].code);
        });
        var guids = [];
        L.wbsHighlightSet.forEach(function(eIdx){
          if(L.els[eIdx] && L.els[eIdx].guid) guids.push(L.els[eIdx].guid);
        });
        if(codes.length) window.onViewerSelectionChanged(guids, codes);
        try{
          window.parent.postMessage({type:'tracker:wbs_select', wbsCodes:codes, globalIds:guids.slice(0, 500)}, '*');
        }catch(e){}
      }, 30);
    });
  }

  /* ---------- 4. Dual-Camera Split Compare Mode (Left=Viewer, Right=Baseline or Updated Schedule 1/2/3) ---------- */
  var camSyncing = false;
  var camBroadcastWired = false;
  var lastCamSentAt = 0;

  function wireCameraBroadcast(L){
    if(camBroadcastWired || !L || !L.controls || !L.controls.addEventListener) return;
    camBroadcastWired = true;
    L.controls.addEventListener('change', function(){
      if(camSyncing) return;
      var now = performance.now();
      if(now - lastCamSentAt < 25) return;
      lastCamSentAt = now;
      var cam = L.getCam();
      try{ window.parent.postMessage({type:'viewer:cam', role:compareRole || 'viewer', p:cam.p, t:cam.t}, '*'); }catch(e){}
    });
  }

  // Always wire camera broadcast on boot so Left Viewer syncs seamlessly with Right Schedule Camera!
  var camBootWait = setInterval(function(){
    var L = window.__lean_tracker;
    if(!L) return;
    clearInterval(camBootWait);
    wireCameraBroadcast(L);
  }, 150);

  async function refreshTrafficLegendAndColors(slotVal, dateStr, hideUnstarted, apply3dPaint){
    var L = window.__lean_tracker;
    if(!L) return;
    var effectiveSlot = slotVal || 'active';
    var res = null;
    try{
      var r = await fetch('/api/4d/actuals?slot=' + encodeURIComponent(effectiveSlot) + '&_ts=' + Date.now());
      res = await r.json();
    }catch(e){ return; }
    if(!res || !res.ok || !res.acts) return;

    var isBaseline = (effectiveSlot === 'baseline');
    var ddStr = res.data_date || dateStr || '2026-11-30';
    var evalDate = dateStr || ddStr;

    var badge = document.getElementById('cmpRoleBadge');
    if(badge && compareRole){
      badge.style.display = 'block';
      badge.className = isBaseline ? 'bl' : 'act';
      var lbl = isBaseline ? 'BASELINE R.03' : (res.slot_name || ('UPDATED SCHEDULE ' + effectiveSlot)).toUpperCase();
      badge.textContent = 'RIGHT · ' + lbl + ' @ ' + evalDate;
    }
    var legTitle = document.getElementById('cmpLegTitle');
    if(legTitle){
      legTitle.textContent = isBaseline
        ? ('🚦 Baseline R.03 @ ' + evalDate)
        : (evalDate !== ddStr ? ('🚦 Traffic Signal (DD: ' + ddStr + ' → ' + evalDate + ')') : ('🚦 Traffic Signal (DD: ' + ddStr + ')'));
    }

    var wbsStatus = {}; // wbs_code -> 'done' | 'active' | 'none'
    var actsByWbs = {};
    Object.keys(res.acts).forEach(function(aid){
      var a = res.acts[aid];
      if(!a || !a.wbs) return;
      (actsByWbs[a.wbs] = actsByWbs[a.wbs] || []).push(a);
    });

    Object.keys(actsByWbs).forEach(function(wc){
      var list = actsByWbs[wc];
      if(isBaseline){
        var allDone = true, anyStarted = false, anyActive = false;
        list.forEach(function(a){
          var bs = a.bl_s || '9999-12-31';
          var bf = a.bl_f || bs;
          if(bf < evalDate){
            anyStarted = true;
          } else if(bs <= evalDate && evalDate <= bf){
            anyActive = true;
            anyStarted = true;
            allDone = false;
          } else {
            allDone = false;
          }
        });
        if(allDone) wbsStatus[wc] = 'done';
        else if(anyActive || anyStarted) wbsStatus[wc] = 'active';
        else wbsStatus[wc] = 'none';
      } else {
        // 3-Color Traffic Signal Status from Selected Schedule evaluated at evalDate:
        // Completed (Green) | In Progress/Active (Amber) | Not Started (Red / hidden)
        var allDone = true, anyActualDone = false, anyActualActive = false;
        list.forEach(function(a){
          var pct = Number(a.pct || 0);
          var isComp = (a.status === 'TK_Complete') || pct >= 100 || !!a.act_f;
          var isAct = !isComp && ((a.status === 'TK_Active') || pct > 0 || !!a.act_s);
          var s = (isComp || isAct) ? (a.act_s || a.fc_s || a.bl_s || '9999-12-31') : (a.fc_s || a.bl_s || '9999-12-31');
          var f = isComp ? (a.act_f || a.fc_f || a.bl_f || s) : (a.fc_f || a.bl_f || s || '9999-12-31');

          if(isComp){
            if(f <= evalDate){ anyActualDone = true; }
            else if(s <= evalDate){ anyActualActive = true; allDone = false; }
            else { allDone = false; }
          } else if(isAct){
            if(evalDate > ddStr){
              if(f <= evalDate){ anyActualDone = true; }
              else if(s <= evalDate){ anyActualActive = true; allDone = false; }
              else { allDone = false; }
            } else {
              allDone = false;
              if(s <= evalDate){ anyActualActive = true; }
            }
          } else {
            if(evalDate > ddStr){
              if(f <= evalDate){ anyActualDone = true; }
              else if(s <= evalDate){ anyActualActive = true; allDone = false; }
              else { allDone = false; }
            } else {
              allDone = false;
            }
          }
        });
        if(allDone && anyActualDone) wbsStatus[wc] = 'done';
        else if(anyActualActive || anyActualDone) wbsStatus[wc] = 'active';
        else wbsStatus[wc] = 'none';
      }
    });

    var cntDone = 0, cntActive = 0, cntNone = 0;
    var COL_DONE   = [34, 197, 94];   // Green (#22c55e)
    var COL_ACTIVE = [245, 158, 11];  // Amber (#f59e0b)
    var COL_NONE   = [239, 68, 68];   // Red (#ef4444)

    if(apply3dPaint) L.hideSet.clear();
    for(var i=0; i<L.visEls.length; i++){
      var e = L.visEls[i];
      var wc = L.wbsOf(e);
      var st = wbsStatus[wc] || 'none';
      if(st === 'done'){ cntDone++; if(apply3dPaint) L.setColor(e.i, COL_DONE); }
      else if(st === 'active'){ cntActive++; if(apply3dPaint) L.setColor(e.i, COL_ACTIVE); }
      else {
        cntNone++;
        if(apply3dPaint){
          L.setColor(e.i, COL_NONE);
          if(hideUnstarted) L.hideSet.add(e.i);
        }
      }
    }

    var elD = document.getElementById('tsCntDone'); if(elD) elD.textContent = cntDone.toLocaleString();
    var elA = document.getElementById('tsCntActive'); if(elA) elA.textContent = cntActive.toLocaleString();
    var elN = document.getElementById('tsCntNone'); if(elN) elN.textContent = cntNone.toLocaleString();

    if(apply3dPaint){
      L.ghost.mode = null;
      L.ghost.set.clear();
      L.colorAttr.needsUpdate = true;
      L.rebuildDraw();
      L.dirty();
    }
  }

  function paintCompareColors(slotVal, dateStr, hideUnstarted){
    return refreshTrafficLegendAndColors(slotVal, dateStr, hideUnstarted, true);
  }

  function setupTrafficLegendUI(){
    var leg = document.getElementById('cmpLegendBox');
    var reopen = document.getElementById('cmpLegendReopen');
    var closeBtn = document.getElementById('cmpLegCloseBtn');
    if(!leg) return;

    if(!compareRole){
      leg.style.display = 'none';
      if(reopen) reopen.style.display = 'none';
      return;
    }

    if(closeBtn){
      closeBtn.onclick = function(){
        leg.style.display = 'none';
        if(reopen) reopen.style.display = 'block';
      };
    }
    if(reopen){
      reopen.onclick = function(){
        leg.style.display = 'block';
        reopen.style.display = 'none';
      };
    }
  }
  setupTrafficLegendUI();

  function initCompareModeIfRequested(){
    var leg = document.getElementById('cmpLegendBox');
    var waitT = setInterval(function(){
      var L = window.__lean_tracker;
      if(!L) return;
      clearInterval(waitT);
      wireCameraBroadcast(L);

      if(compareRole){
        // Auto-collapse #left sidebar in Split Compare Right Camera so legend & 3D model are 100% visible!
        var hideLeftBtn = document.getElementById('hideLeft');
        if(hideLeftBtn) hideLeftBtn.click();
        if(leg) leg.style.display = 'block';
        paintCompareColors(compareSlot, compareDate, compareHideUnstarted);
      }
    }, 120);
  }
  initCompareModeIfRequested();

  /* ---------- 5. Suite Theme Sync ---------- */
  function applyViewerTheme(theme){
    if(theme !== 'light' && theme !== 'dark') return;
    document.documentElement.dataset.theme = theme;
    var L = window.__lean_tracker;
    if(L && L.setTheme) L.setTheme(theme);
  }
  try{
    var initTheme = localStorage.getItem('hac_suite_theme');
    if(initTheme === 'light' || initTheme === 'dark'){
      document.documentElement.dataset.theme = initTheme;
      var tWait = setInterval(function(){
        if(!window.__lean_tracker) return;
        clearInterval(tWait);
        applyViewerTheme(initTheme);
      }, 120);
    }
  }catch(e){}

  /* ---------- 6. Highlight & Message Bridge ---------- */
  function highlightByWbsOrGuids(wbsCode, guids, isolateMode, flyMode){
    var L = window.__lean_tracker;
    if(!L) return;
    var gmap = getGuidMap(L);
    var matched = [];
    if(wbsCode){
      for(var i=0; i<L.visEls.length; i++){
        var e = L.visEls[i];
        if(L.wbsOf(e) === wbsCode) matched.push(e.i);
      }
    }
    if(!matched.length && guids && guids.length){
      var seen = new Set();
      for(var j=0; j<guids.length; j++){
        var arr = gmap.get(guids[j]);
        if(arr){
          for(var k=0; k<arr.length; k++){
            if(!seen.has(arr[k])){ seen.add(arr[k]); matched.push(arr[k]); }
          }
        }
      }
    }
    window.__lean_suppress = true;
    try{
      if(isolateMode && matched.length){
        L.isoSet(new Set(matched));
      } else if(L.ghost.mode === 'set'){
        L.ghost.mode = null;
        L.ghost.set.clear();
        L.rebuildDraw();
      }
      L.selectIdx(matched, false);
      if(flyMode !== false && matched.length > 0){
        L.fitBox(L.selBox());
      }
      if(wbsCode) window.onViewerSelectionChanged(guids || [], [wbsCode]);
    }finally{
      window.__lean_suppress = false;
    }
  }

  window.addEventListener('message', function(ev){
    var d = ev.data;
    if(!d || !d.type) return;
    if(d.type === 'suite:theme'){
      applyViewerTheme(d.theme);
      return;
    }
    var L = window.__lean_tracker;
    if(!L) return;

    if(d.type === 'viewer:sync_cam' && d.p && d.t){
      camSyncing = true;
      try{ L.setCam(d.p, d.t); }finally{ camSyncing = false; }
    } else if(d.type === 'viewer:compare_update'){
      if(d.slot) compareSlot = d.slot;
      compareDate = d.date || compareDate;
      compareHideUnstarted = !!d.hideUnstarted;
      paintCompareColors(compareSlot, compareDate, compareHideUnstarted);
    } else if(d.type === 'tracker:highlight'){
      if(d.activityId) currentActiveActId = d.activityId;
      highlightByWbsOrGuids(d.wbsCode || '', d.globalIds || [], !!d.isolate, d.fly !== false);
    } else if(d.type === 'tracker:clear_4d'){
      L.isoSet(null);
      L.ghost.mode = null;
      L.ghost.set.clear();
      L.rebuildDraw();
      L.resetColors();
    }
  });

  var initWbs = params.get('wbs') || '';
  var initAct = params.get('act') || '';
  if(initWbs || initAct){
    var timer = setInterval(async function(){
      if(!window.__lean_tracker) return;
      clearInterval(timer);
      if(initWbs){
        highlightByWbsOrGuids(initWbs, [], params.get('iso') === '1', true);
      } else if(initAct){
        try{
          var r = await fetch('/api/wbs/guids?activity_id=' + encodeURIComponent(initAct));
          var res = await r.json();
          highlightByWbsOrGuids(res.wbs_code || '', res.globalIds || [], params.get('iso') === '1', true);
        }catch(e){}
      }
    }, 120);
  }
})();
</script>
""".encode("utf-8")

def main():
    src = sys.argv[1] if len(sys.argv) > 1 else LEAN_VIEWER_VIEW
    if not os.path.exists(src):
        print(f"SOURCE NOT FOUND: {src}")
        sys.exit(1)

    with open(src, "rb") as f:
        data = f.read()

    if LEAN_HOOK_TARGET not in data:
        print("WARNING: Could not find LEAN_HOOK_TARGET in source lean viewer!")
    else:
        data = data.replace(LEAN_HOOK_TARGET, LEAN_HOOK_REPLACEMENT, 1)

    if WBS_FIELDS_TARGET in data:
        data = data.replace(WBS_FIELDS_TARGET, WBS_FIELDS_REPLACEMENT, 1)
        print("   Patched native WBS fields -> [WBS ID, WBS Name, WBS Path]")
    else:
        print("WARNING: Could not find WBS_FIELDS_TARGET in source lean viewer!")

    if TAIL_ROWS_TARGET in data:
        data = data.replace(TAIL_ROWS_TARGET, TAIL_ROWS_REPLACEMENT, 1)
        print("   Stripped redundant Block / Storey / Z min-max rows from native element table")
    else:
        print("WARNING: Could not find TAIL_ROWS_TARGET in source lean viewer!")

    if ZONE_LABEL_TARGET in data:
        data = data.replace(ZONE_LABEL_TARGET, ZONE_LABEL_REPLACEMENT, 1)
        print("   Reduced 3D Zone-ID label sprite scale (0.02 -> 0.0085, font 34px -> 26px)")
    else:
        print("WARNING: Could not find ZONE_LABEL_TARGET in source lean viewer!")

    head_end = b"</head>"
    if head_end in data:
        data = data.replace(head_end, DYN_STYLES + head_end, 1)

    marker = b"</body>"
    i = data.rfind(marker)
    if i == -1:
        print("Could not find </body> in source viewer.")
        sys.exit(1)

    patched = data[:i] + BRIDGE + data[i:]
    os.makedirs(os.path.dirname(OUT_STATIC), exist_ok=True)
    with open(OUT_STATIC, "wb") as f:
        f.write(patched)
    print(f"OK {OUT_STATIC} ({len(patched):,} bytes, built from {os.path.basename(src)})")

if __name__ == "__main__":
    main()
