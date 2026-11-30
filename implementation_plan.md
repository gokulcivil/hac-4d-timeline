# Revised Implementation Plan: Full-Project 4D Structural Timeline & Django Element Tracker

This revised plan incorporates all four of your review comments:
1. **Whole-Project Source from `SSC_Combined_lean_viewer.html` & `Baseline R3 Structural Activities.xlsx`**: Uses [SSC_Combined_lean_viewer.html](file:///d:/HAC/Programmes/34.timeline/Combined/Structural/output/web/SSC_Combined_lean_viewer.html) (and the pipeline data from [Combined/Structural/scripts/](file:///d:/HAC/Programmes/34.timeline/Combined/Structural/scripts)) together with [Baseline R3 Structural Activities.xlsx](file:///d:/HAC/Programmes/34.timeline/xer/Baseline%20R3%20Structural%20Activities.xlsx) (**12,493 elements** mapped across `OR7/RMA`, `Block A`, `Block B`, and `Block C`). [BlockA/Structural/CLAUDE.md](file:///d:/HAC/Programmes/34.timeline/BlockA/Structural/CLAUDE.md) and [4D_BlockA_Viewer_latest.html](file:///d:/HAC/Programmes/34.timeline/BlockA/Structural/output/web/4D_BlockA_Viewer_latest.html) are used **strictly as the UX / 4D feature reference**.
2. **100% WBS-Driven Mapping (No P1/P2 Zone Heuristics)**: Every element is linked to the schedule strictly by its mapped **WBS ID** (`Elements` sheet `WBS ID` & `SSC_Combined_lean_viewer.html` embedded `wbs.existing` map $\leftrightarrow$ `R3` sheet `WBS Code`), never by P1/P2 zone or axis-11 geometric rules.
3. **Cuplock Slab Scaffolding Added for `B1` and `GF` Slabs (in addition to `1F`..`URF`)**: Generates procedural `1.5 m × 1.5 m` cuplock scaffolding for **`B1` Slab** (standing on `B2` / `FL` top up to `B1` slab soffit) and **`GF` Slab** (standing on `B1` slab top up to `GF` slab soffit) as well as **`1F` through `URF` Slabs** across all blocks whenever the WBS group has a `Scaffolding` activity.
4. **Adjustable Width Splitter + Hide & Reopen Buttons for 3D Stage & Right Window**: Adds a draggable vertical splitter handle (`#splitHandle`) between the 3D Stage and the Right Window to freely resize both panes (saved in `localStorage`), plus a **Hide `▸`** button and a floating **Reopen `◂`** edge tab so the 3D Stage can expand to full width and reopen at any time.

---

## 1. Architecture & Data Pipeline Overview

```mermaid
flowchart LR
  CS[("Combined/Structural/scripts/<br/>merge_viewer_data.py<br/>combine_element_ids.py")] --> LEAN[("Combined/Structural/output/web/<br/>SSC_Combined_lean_viewer.html<br/>(Whole project geometry + WBS map)")]
  XLSX[("xer/Baseline R3 Structural<br/>Activities.xlsx<br/>(R3 WBS + 12,493 WBS-mapped elements)")] --> SEED["django_4d_tracker/scripts/<br/>seed_db.py"]
  LEAN --> BUILD["django_4d_tracker/scripts/<br/>build_4d_data.py"]
  XLSX --> BUILD
  SEED --> DB[("django_4d_tracker/db/<br/>tracker.sqlite3<br/>(258 WBS, 1,764 Acts, 12,493 Els)")]
  BUILD --> SCAF["Cuplock Scaffolding Generator<br/>(B1, GF, 1F..URF Slabs, 1.5m grid)"]
  SCAF --> UI["django_4d_tracker/templates/<br/>tracker/dashboard.html<br/>(4D Control Room + Resizable Right Pane)"]
  DB <--> API["Django REST API<br/>(/api/schedule_hierarchy, /api/progress/bulk)"]
  API <--> UI
```

> [!IMPORTANT]
> **Self-Contained in `django_4d_tracker/`**: All generated scripts, SQLite database (`db/tracker.sqlite3`), static 4D data bundles, and templates live inside [django_4d_tracker/](file:///d:/HAC/Programmes/34.timeline/django_4d_tracker). Existing folders (`Combined`, `BlockA`, `BlockB`, `BlockC`, `OR7`, `xer`) are read-only sources and are never modified.

---

## 2. Core 4D Rules & WBS Mapping

### 2.1 Direct WBS ID Mapping (Whole Project: `OR7/RMA` + `BA` + `BB` + `BC`)
- **Geometry & WBS Source**: Extracted directly from the embedded payload (`<script id="data">`) in [SSC_Combined_lean_viewer.html](file:///d:/HAC/Programmes/34.timeline/Combined/Structural/output/web/SSC_Combined_lean_viewer.html) (`positions`, `indices`, `instances`, `manifest`, `elements`, `wbs.existing`) and cross-checked with [Baseline R3 Structural Activities.xlsx](file:///d:/HAC/Programmes/34.timeline/xer/Baseline%20R3%20Structural%20Activities.xlsx).
- **WBS Animation Groups (`G`)**:
  - Each of the **258 mapped WBS codes** (`WBS Level != "Act"`) forms one 4D group `G` (`block_villa`, `floor` ordered `FL -> B2 -> B1 -> GF -> 1F -> 2F -> 3F -> 4F -> 5F -> RF -> URF`, `part`, `structural_element`, `wbs_code`, `wbs_name`, `ifc_elements_count`).
  - Child `"Act"` leaf activities (`1,764` tasks, excluding `"Summary"` hammock lines) drive the stage progression of their parent WBS group `G` and are **never double-counted** in element totals.
- **Stage Buckets & Priority Rank** (reference style from `4D_BlockA_Viewer_latest.html`):
  | Stage Bucket | P6 Stage Activities in `R3` | Rank | CSS Variable / Colour |
  |---|---|---|---|
  | **0 — Formwork** | `Vapour Retarder`, `Scaffolding`, `Formwork`, `Insulation` | `0 – 1` | `--form: #f08a1c` (Orange) |
  | **1 — Reinforcement** | `Reinforcement`, `Embedded Item` | `2 – 3` | `--rebar: #2f6bff` (Blue) |
  | **2 — Pouring** | `Concrete Pouring` | `4` | `--pour: #22b04b` (Green) |
  | **3 — Curing / Strip** | `Curing`, `De-Shuttering` | `5 – 6` | `--cure: #a64dff` (Purple) |
  | **Cuplock Scaffold** | `Slab Scaffolding` $\rightarrow$ `Slab De-Shuttering` | Instanced | `--scaf: #12a5a5` (Teal) |
- **Group State Machine (`gState(G, t)`)**:
  -Supports switching between **Baseline Target Dates** (`bl_start` / `bl_finish`) and **Actual / Forecast Dates** (`actual_start` / `actual_finish` / `remaining_d` from `tracker.sqlite3`).
  - If $t < G_{\text{start}}$: **Not Started** (`s = 0` $\rightarrow$ Ghost or Hidden).
  - If $t \ge G_{\text{finish}}$: **Completed** (`s = 2` $\rightarrow$ Concrete grey, Element type, Floor, or Block colour).
  - If $G_{\text{start}} \le t < G_{\text{finish}}$: **In Progress** (`s = 1` $\rightarrow$ highest-rank active stage at $t$, retaining the last stage colour across any gaps between sequential stages in $G$).

### 2.2 Cuplock Slab Scaffolding for `B1`, `GF`, and `1F`..`URF` Slabs
- Generated for **every Slab WBS group across `B1`, `GF`, `1F`, `2F`, `3F`, `4F`, `5F`, `RF`, and `URF`** (across `OR7/RMA`, `Block A`, `Block B`, `Block C`) that has a `Scaffolding` activity:
  - **Vertical Base & Soffit Levels per Storey**:
    - **`B1` Slab**: Posts stand on the top of the `B2` / Foundation (`FL`) slab below (or bottom of `B2` columns/walls in that footprint) up to the `B1` slab soffit.
    - **`GF` Slab**: Posts stand on the top of the `B1` slab below (or bottom of `B1` columns/walls) up to the `GF` slab soffit.
    - **`1F`..`URF` Slabs**: Posts stand on the top of the floor slab immediately below (`GF` $\rightarrow$ `1F`, `1F` $\rightarrow$ `2F`, …, `RF` $\rightarrow$ `URF`) up to the slab soffit.
  - **1.5 m Cuplock Lattice**: Vertical standards, base plates, U-heads, and X/Z cup-node ledgers every `1.5 m` in elevation, erected progressively (`0% -> 100%`) during the WBS group's `Scaffolding` activity, kept standing during `Formwork`, `Reinforcement`, `Pouring`, and `Curing`, and dismantled progressively (`0% -> 100%`) during `De-Shuttering`.
  - Note: Because the whole project has more than 64 WBS groups, the scaffold shader uses a **DataTexture (`scafTex`)** instead of a fixed `uniform vec4 uGS[64]` array so an unlimited number of slab WBS groups across `B1`, `GF`, and `1F`..`URF` are supported without any WebGL uniform limit!

---

## 3. Adjustable Split Layout (3D Stage & Right Window) + Hide / Reopen Controls

```
+-----------------------------------------------------------------------------------+
| HEADER: Brand · Block Filter (All/RMA/BA/BB/BC) · Date Readout · View Mode Tabs   |
+--------------------------------------------------+---+----------------------------+
| 3D STAGE (#stage, flex: 1)                       | | | RIGHT WINDOW (#side)       |
|  +------------------+      +------------------+  | | | [Hide ▸] [Width: 260-850px]|
|  | Stage / Pour     |      | Iso | Plan |     |  |R| | -------------------------- |
|  | Legend & Counts  |      | Front | Side |   |  |E| | • Progress & Storey Bars   |
|  +------------------+      | Focus Active     |  |S| |   (FL->B2->B1->GF->1F..URF)|
|                            +------------------+  |I| | • Active Now Activities    |
|                                                  |Z| | • Selected Element +       |
|                     [3D Model]                   |E| |   Django Actuals Updater   |
|                                                  |R| | • Display / Pour Buckets   |
|                                               [◂]| | | • Filter (Block/Floor/WBS) |
|                                          (Reopen)| | | • Gantt / WBS Tree Tabs    |
+--------------------------------------------------+---+----------------------------+
| BOTTOM DOCK (#dock): Transport (⏮ -7d -1d Play +1d +7d ⏭ ◂event▸) + SVG S-Curve   |
+-----------------------------------------------------------------------------------+
```

- **Draggable Vertical Splitter (`#resizer`)**:
  - Positioned between `#stage` (3D Stage) and `#side` (Right Window).
  - Dragging left/right smoothly resizes the Right Window from `260 px` up to `65%` of the viewport width while the 3D Stage automatically resizes via `ResizeObserver` (`localStorage.setItem('hac_4d_side_w', width)`).
  - Double-clicking the splitter resets the Right Window to its default width (`380 px`).
- **Hide & Reopen Buttons**:
  - **Hide Button (`#hideSideBtn`, `"Hide ▸"`)** at the top of the Right Window collapses `#side` and `#resizer`, giving the 3D Stage **100% viewport width**.
  - **Reopen Button (`#reopenSideBtn`, `"◂ Controls"`)** docked on the top-right edge of the 3D Stage appears whenever the Right Window is hidden; clicking it (or pressing a shortcut / clicking an element) restores the Right Window to its saved width.
  - When switching the Right Window to the **Interactive Stage Gantt** or **Hierarchical WBS Schedule Explorer** tab, a quick-expand button (`⤢ Wide` / `⤡ Compact`) lets you widen the Right Window to `55%` width with one click while keeping the 3D Stage live alongside it.

---

## 4. Implementation Steps (Strictly Inside `django_4d_tracker/`)

1. **`django_4d_tracker/scripts/build_4d_data.py`**:
   - Reads the embedded geometry & WBS map directly from [SSC_Combined_lean_viewer.html](file:///d:/HAC/Programmes/34.timeline/Combined/Structural/output/web/SSC_Combined_lean_viewer.html) and schedule hierarchy from [Baseline R3 Structural Activities.xlsx](file:///d:/HAC/Programmes/34.timeline/xer/Baseline%20R3%20Structural%20Activities.xlsx).
   - Builds the procedural cuplock scaffolding lattice for **`B1`, `GF`, and `1F`..`URF` Slab WBS groups** that have a `Scaffolding` activity.
   - Writes the compact 4D payload to `django_4d_tracker/static/viewer/combined_4d_payload.js` (or embeds it for instant startup).
2. **`django_4d_tracker/templates/tracker/dashboard.html`**:
   - Implements the **4D Control Room UI** modeled on [4D_BlockA_Viewer_latest.html](file:///d:/HAC/Programmes/34.timeline/BlockA/Structural/output/web/4D_BlockA_Viewer_latest.html) (`#stage` with DataTexture 2-pass shader + DataTexture cuplock scaffold shader, `#resizer` drag handle + Hide/Reopen buttons, `#side` with per-floor `FL -> URF` progress bars, active activities, element inspector, inline Django DB actuals editor, Interactive Stage Gantt tab, and Collapsible WBS Hierarchy Explorer tab, plus `#dock` with transport controls, event stepping, SVG export, and interactive S-curve).
3. **`django_4d_tracker/tracker/views.py` & `urls.py`**:
   - Provides `/api/schedule_hierarchy`, `/api/elements`, `/api/progress/bulk` so saving `Actual Start`, `Actual Finish`, `Physical %`, `Remaining Duration (d)`, and `Data Date` updates `tracker.sqlite3` and immediately refreshes the 4D timeline and S-curve in place.
4. **Verification**:
   - Run `build_4d_data.py`, verify cuplock scaffolding on `B1`, `GF`, and `1F`..`URF` slabs, verify the 12,493 WBS-mapped elements across `OR7/RMA`, `BA`, `BB`, `BC`, and test the Django API endpoints and resizable UI.
