#!/usr/bin/env python3
r"""
patch_viewer.py - Generates `static/viewer/lean_viewer_view.html` from
`D:\HAC\Programmes\34.timeline\Combined\Structural\output\web\SSC_Combined_lean_viewer_view.html`
with:
1. Full preservation of the white floating bottom bar (`#bar`) features:
   `Views ▾ | Perspective | Walk | Section box | Cut at level | Ghost ▾ | Hide/Isolate ▾ | Show all | Reset | Sky: Dark | Measure | Markup | Save image | WBS | Export ▾`.
2. Dynamic Schedule Actuals Editor in the Right Info Panel (`#right`) & bidirectional `postMessage` bridge:
   - Selecting any element or WBS node in the 3D Viewer displays its linked Primavera P6 stage activities
     and lets the user update `Actual Start`, `Actual Finish`, `Physical % Complete`, and `Remaining Duration`
     directly from the 3D Viewer (syncing live to the Django database and parent Tracker window).
   - Supports URL deep-links (`?wbs=...`, `?act=...`, `?iso=1`) and `postMessage({type:'tracker:highlight', ...})`.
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
    b'selBox:Kt,wbsOf:F,wbsPickSet:dn,wbsHighlightSet:te,wbsNodes:gt,applyWbsPick:Co,hideSet:ue,isoSet:function(s){_e=s;We()},'
    b'notifyParent:function(){try{if(window.__lean_suppress)return;var g=[],w=[];vt.forEach(function(idx){if(d[idx]){if(d[idx].guid)g.push(d[idx].guid);var wc=F(d[idx]);if(wc&&w.indexOf(wc)<0)w.push(wc)}});'
    b'window.onViewerSelectionChanged&&window.onViewerSelectionChanged(g,w);'
    b'if(g.length)window.parent.postMessage({type:"tracker:select",globalIds:g,wbsCodes:w},"*")}catch(e){}}},'
    b'window.parent.postMessage({type:"tracker:ready",viewer:"lean",elements:h.length},"*")),'
    b'requestAnimationFrame(qp)'
)

DYN_STYLES = b"""
<style>
  #right { width: 345px !important; }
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
  }
  .p6-save-btn {
    margin-top: 8px;
    width: 100%;
    background: #2563eb !important;
    border-color: #3b82f6 !important;
    color: #fff !important;
    font-weight: 600 !important;
    padding: 6px 10px !important;
  }
  .p6-save-btn:hover { background: #1d4ed8 !important; }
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
</style>
"""

BRIDGE = b"""
<script>
(function(){
  var params = new URLSearchParams(window.location.search);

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

  var cachedWbsActs = {};
  var currentActiveActId = params.get('act') || '';

  window.onViewerSelectionChanged = async function(guids, wbsCodes){
    var rightEl = document.getElementById('right');
    if(!rightEl || rightEl.style.display === 'none') return;
    var wcode = (wbsCodes && wbsCodes[0]) || '';
    if(!wcode) return;

    var existingBox = document.getElementById('p6DynBox');
    if(!existingBox){
      existingBox = document.createElement('div');
      existingBox.id = 'p6DynBox';
      existingBox.className = 'p6-dyn-box';
      rightEl.appendChild(existingBox);
    }
    existingBox.innerHTML = '<h4><span>\xF0\x9F\x93\x8B P6 Schedule Progress</span><small>' + wcode.split('.').slice(-2).join('.') + '</small></h4><div style="color:#93a0b2">Loading linked P6 activities\xE2\x80\xA6</div>';

    try{
      if(!cachedWbsActs[wcode]){
        var r = await fetch('/api/elements?wbs_code=' + encodeURIComponent(wcode) + '&limit=50');
        var data = await r.json();
        var byAct = {};
        (data.rows || []).forEach(function(row){
          if(!byAct[row.activity_id]){
            byAct[row.activity_id] = {
              activity_id: row.activity_id,
              activity_name: row.activity_name,
              stage_code: row.stage_code,
              bl_start: row.bl_start,
              bl_finish: row.bl_finish,
              duration_d: row.duration_d,
              actual_start: row.actual_start || row.bl_start || '',
              actual_finish: row.actual_finish || '',
              pct_physical: row.pct_physical || 0,
              remaining_d: row.remaining_d != null ? row.remaining_d : row.duration_d
            };
          }
        });
        cachedWbsActs[wcode] = Object.values(byAct);
      }
      var acts = cachedWbsActs[wcode] || [];
      if(!acts.length){
        existingBox.innerHTML = '<h4>\xF0\x9F\x93\x8B P6 Schedule Progress</h4><div style="color:#93a0b2">No linked P6 stage activities for this WBS.</div>';
        return;
      }
      var selAct = acts.find(function(a){ return a.activity_id === currentActiveActId; }) || acts[0];
      renderDynEditor(existingBox, wcode, acts, selAct);
    }catch(err){
      existingBox.innerHTML = '<h4>\xF0\x9F\x93\x8B P6 Schedule Progress</h4><div style="color:#f87171">Could not load P6 activities.</div>';
    }
  };

  function renderDynEditor(container, wcode, acts, selAct){
    var opts = acts.map(function(a){
      var s = a.activity_id === selAct.activity_id ? 'selected' : '';
      return '<option value="' + a.activity_id + '" ' + s + '>[' + a.stage_code + '] ' + a.activity_id + ' \xE2\x80\x94 ' + a.activity_name + ' (' + Math.round(a.pct_physical||0) + '%)</option>';
    }).join('');

    container.innerHTML =
      '<h4><span>\xF0\x9F\x93\x8B P6 Activity Progress</span><small style="color:#93c5fd">' + acts.length + ' stages</small></h4>' +
      '<select id="p6DynActSel">' + opts + '</select>' +
      '<div class="p6-dyn-grid">' +
        '<label>Actual Start<input type="date" id="p6DynActS" value="' + (selAct.actual_start || selAct.bl_start || '') + '"></label>' +
        '<label>Actual Finish<input type="date" id="p6DynActF" value="' + (selAct.actual_finish || '') + '"></label>' +
        '<label>Physical % Complete<input type="number" id="p6DynPct" min="0" max="100" step="5" value="' + Math.round(selAct.pct_physical || 0) + '"></label>' +
        '<label>Remaining Dur (d)<input type="number" id="p6DynRem" min="0" step="0.5" value="' + (selAct.remaining_d != null ? selAct.remaining_d : selAct.duration_d) + '"></label>' +
      '</div>' +
      '<button class="p6-save-btn" id="p6DynSaveBtn">\xF0\x9F\x92\xBE Save Update to P6 Tracker &amp; 4D DB</button>' +
      '<div class="p6-jump-row">' +
        '<a href="/?act=' + encodeURIComponent(selAct.activity_id) + '" target="_top">Open in P6 Tracker</a>' +
        '<a href="/4d-timeline/?wbs=' + encodeURIComponent(wcode) + '" target="_top">Open in 4D Timeline</a>' +
      '</div>';

    document.getElementById('p6DynActSel').onchange = function(ev){
      var nextAct = acts.find(function(a){ return a.activity_id === ev.target.value; }) || acts[0];
      currentActiveActId = nextAct.activity_id;
      renderDynEditor(container, wcode, acts, nextAct);
    };

    document.getElementById('p6DynPct').oninput = function(ev){
      var p = Math.max(0, Math.min(100, parseFloat(ev.target.value || '0')));
      document.getElementById('p6DynRem').value = Math.max(0, Math.round(selAct.duration_d * (1 - p / 100) * 10) / 10);
    };

    document.getElementById('p6DynSaveBtn').onclick = async function(){
      var btn = document.getElementById('p6DynSaveBtn');
      btn.textContent = 'Saving\xE2\x80\xA6';
      var payload = {
        activity_id: selAct.activity_id,
        actual_start: document.getElementById('p6DynActS').value || null,
        actual_finish: document.getElementById('p6DynActF').value || null,
        pct_physical: parseFloat(document.getElementById('p6DynPct').value || '0'),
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
          selAct.remaining_d = payload.remaining_d;
          btn.textContent = '\xE2\x9C\x93 Saved (' + res.updated_elements + ' BIM elements updated)';
          try{
            window.parent.postMessage({
              type: 'tracker:activity_updated',
              activity_id: selAct.activity_id,
              wbs_code: wcode,
              payload: payload
            }, '*');
          }catch(e){}
          setTimeout(function(){ btn.textContent = '\xF0\x9F\x92\xBE Save Update to P6 Tracker & 4D DB'; }, 2000);
        }
      }catch(e){
        btn.textContent = 'Save failed';
      }
    };
  }

  var canvasEl = document.getElementById('c');
  if(canvasEl){
    canvasEl.addEventListener('pointerup', function(){
      setTimeout(function(){
        var L = window.__lean_tracker;
        if(L && L.selSet && L.selSet.size > 0){
          L.notifyParent();
        }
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
      if(wbsCode) window.onViewerSelectionChanged([], [wbsCode]);
    }finally{
      window.__lean_suppress = false;
    }
  }

  window.addEventListener('message', function(ev){
    var d = ev.data;
    if(!d || !d.type) return;
    var L = window.__lean_tracker;
    if(!L) return;

    if(d.type === 'tracker:highlight'){
      if(d.activityId) currentActiveActId = d.activityId;
      highlightByWbsOrGuids(d.wbsCode || '', d.globalIds || [], !!d.isolate, d.fly !== false);
    }
    else if(d.type === 'tracker:clear_4d'){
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
"""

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
