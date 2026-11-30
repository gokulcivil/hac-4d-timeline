#!/usr/bin/env python3
r"""
patch_viewer.py - Create a Tracker-aware & 4D Stage-Color-enabled copy of the new
Combined Structural Lean Viewer (`Combined/Structural/output/web/SSC_Combined_lean_viewer.html`)
inside `django_4d_tracker/static/viewer/combined_viewer_4d.html`.

Does NOT modify any files outside `django_4d_tracker/`.

Capabilities added by the bridge for SSC_Combined_lean_viewer.html:
1. 3D -> Django Tracker:
   - Single-click or box-select in the 3D Lean Viewer immediately posts
     `{type: 'tracker:select', globalIds: [...]}` to the Django parent window.
   - Clicking a WBS node in the Lean Viewer's own WBS tree posts
     `{type: 'tracker:wbs_select', wbsCode: '...', globalIds: [...]}` to the Django parent window.
2. Django Tracker -> 3D Lean Viewer:
   - `{type: 'tracker:highlight', globalIds: [...], fly: true}`:
     Selects matching elements (by `guid` or `pguid` for split parts) and flies camera to fit them.
   - `{type: 'tracker:4d_frame', stageColors: {guid: '#rrggbb'}, wbsColors: {wbsCode: '#rrggbb'}}`:
     Uses the Lean Viewer's native hardware vertex-color buffer (`De`) and native 2-pass ghosting
     index buffer (`jt.mode = 'set'`, `We()`) to color active elements by Activity Stage Color,
     completed elements in emerald (`#10b981`), and future elements as a 16%-opacity ghost!
   - `{type: 'tracker:clear_4d'}`:
     Restores default viewer colors and opacity in 1ms.
"""
import os
import sys
import hashlib

HERE = os.path.dirname(os.path.abspath(__file__))
DJANGO_ROOT = os.path.abspath(os.path.join(HERE, ".."))
PROJECT_ROOT = os.path.abspath(os.path.join(DJANGO_ROOT, ".."))
LEAN_VIEWER = os.path.join(PROJECT_ROOT, "Combined", "Structural", "output", "web", "SSC_Combined_lean_viewer.html")
OUT_VIEWER = os.path.join(DJANGO_ROOT, "static", "viewer", "combined_viewer_4d.html")

LEAN_HOOK_TARGET = b'j(),Zt(),cn(),We(),ni(),gn(),requestAnimationFrame(qp)'
LEAN_HOOK_REPLACEMENT = (
    b'j(),Zt(),cn(),We(),ni(),gn(),'
    b'(window.__lean_tracker={els:d,visEls:h,selSet:vt,selectIdx:de,setColor:De,resetColors:cn,'
    b'colorAttr:P.attributes.color,ghost:jt,rebuildDraw:We,dirty:Nt,fitBox:function(bx){Jt(bx,ce.iso)},'
    b'selBox:Kt,wbsOf:F,wbsPickSet:dn,wbsHighlightSet:te,wbsNodes:gt,applyWbsPick:Co,'
    b'notifyParent:function(){try{if(window.__lean_suppress)return;var g=[];vt.forEach(function(idx){if(d[idx]&&d[idx].guid)g.push(d[idx].guid)});'
    b'if(g.length)window.parent.postMessage({type:"tracker:select",globalIds:g},"*")}catch(e){}}},'
    b'window.parent.postMessage({type:"tracker:ready",viewer:"lean",elements:h.length},"*")),'
    b'requestAnimationFrame(qp)'
)

BRIDGE = """
<script>
(function(){
  function hexToRgb(hex){
    var s = String(hex || '#3b82f6').replace('#','');
    if(s.length === 3) s = s[0]+s[0]+s[1]+s[1]+s[2]+s[2];
    var n = parseInt(s, 16);
    return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
  }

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

  // Forward 3D canvas clicks / box-selection & WBS tree picks to Django Parent Tracker
  var canvasEl = document.getElementById('c');
  if(canvasEl){
    canvasEl.addEventListener('pointerup', function(){
      setTimeout(function(){
        var L = window.__lean_tracker;
        if(L && L.selSet && L.selSet.size > 0){
          L.notifyParent();
        }
      }, 20);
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
        try{
          window.parent.postMessage({type:'tracker:wbs_select', wbsCodes:codes, globalIds:guids.slice(0, 500)}, '*');
        }catch(e){}
      }, 25);
    });
  }

  // Listen for commands from Django Parent Tracker
  window.addEventListener('message', function(ev){
    var d = ev.data;
    if(!d || !d.type) return;
    var L = window.__lean_tracker;
    if(!L) return;
    var gmap = getGuidMap(L);

    if(d.type === 'tracker:highlight'){
      var guids = d.globalIds || [];
      var wbsCode = d.wbsCode || '';
      var matched = [];
      if(wbsCode){
        for(var i=0; i<L.visEls.length; i++){
          var e = L.visEls[i];
          if(L.wbsOf(e) === wbsCode) matched.push(e.i);
        }
      }
      if(!matched.length && guids.length){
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
        // Clear any 4D ghost mode so selection is clearly visible
        if(L.ghost.mode === 'set'){
          L.ghost.mode = null;
          L.ghost.set.clear();
          L.rebuildDraw();
        }
        L.selectIdx(matched, false);
        if(d.fly !== false && matched.length > 0){
          L.fitBox(L.selBox());
        }
      }finally{
        window.__lean_suppress = false;
      }
    }
    else if(d.type === 'tracker:clear_4d'){
      L.ghost.mode = null;
      L.ghost.set.clear();
      L.rebuildDraw();
      L.resetColors();
    }
    else if(d.type === 'tracker:4d_frame'){
      var stageColors = d.stageColors || {}; // {guid: '#hex'}
      var wbsColors = d.wbsColors || {};     // {wbsCode: '#hex'}
      var rgbCache = {};
      function getRgb(hex){
        return rgbCache[hex] || (rgbCache[hex] = hexToRgb(hex));
      }
      var ghostRgb = [110, 125, 145];
      var ghostSet = new Set();

      for(var i=0; i<L.visEls.length; i++){
        var e = L.visEls[i];
        var wcode = L.wbsOf(e);
        var hex = stageColors[e.guid] || (e.pguid && stageColors[e.pguid]) || (wcode && wbsColors[wcode]);
        if(hex){
          L.setColor(e.i, getRgb(hex));
        } else {
          L.setColor(e.i, ghostRgb);
          ghostSet.add(e.i);
        }
      }
      L.ghost.mode = 'set';
      L.ghost.set = ghostSet;
      L.colorAttr.needsUpdate = true;
      L.rebuildDraw();
      L.dirty();
    }
  });
})();
</script>
"""

def main():
    src = sys.argv[1] if len(sys.argv) > 1 else LEAN_VIEWER
    if not os.path.exists(src):
        print(f"SOURCE NOT FOUND: {src}")
        sys.exit(1)

    with open(src, "rb") as f:
        data = f.read()

    if LEAN_HOOK_TARGET not in data:
        print("WARNING: Could not find LEAN_HOOK_TARGET in source lean viewer!")
    else:
        data = data.replace(LEAN_HOOK_TARGET, LEAN_HOOK_REPLACEMENT, 1)

    marker = b"</body>"
    i = data.rfind(marker)
    if i == -1:
        print("Could not find </body> in source viewer.")
        sys.exit(1)

    patched = data[:i] + BRIDGE.encode("utf-8") + data[i:]
    os.makedirs(os.path.dirname(OUT_VIEWER), exist_ok=True)
    with open(OUT_VIEWER, "wb") as f:
        f.write(patched)
    print(f"OK {OUT_VIEWER} ({len(patched):,} bytes, patched from {os.path.basename(src)})")
    print("source sha256:", hashlib.sha256(data).hexdigest()[:12])

if __name__ == "__main__":
    main()
