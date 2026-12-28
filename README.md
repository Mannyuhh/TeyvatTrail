# Teyvat Trail

A standalone local Windows companion for Genshin Impact. Unofficial fan project, with no affiliation with HoYoverse. The game and its assets remain the property of their owners.

## Download and run

Download **TeyvatTrail.exe** from [Releases](https://github.com/Mannyuhh/TeyvatTrail/releases). This is an early beta, not a verified completion tracker. The Windows release is unsigned; inspect the source and verify the published SHA-256 before running it. Keep the EXE in its own writable folder and start it. Your progress is stored locally next to the executable in TeyvatTrail-user. Press **Alt+0** in the game to open settings.

## Run from source

Double-click **app/Launch.cmd** after installing the dependencies (see Building below). The source launcher uses Python with Tk installed; Python 3.13 x64 is the tested build environment. The portable executable includes OpenCV and NumPy; no separate Python installation or administrator rights are required. Keep the game in borderless or windowed mode. The overlay will only appear when a window titled Genshin Impact or 原神 is in the foreground.

## In-game overlay controls

Press **Alt+0** while Genshin is focused. The game dims and displays a borderless control menu. Drag the title bar to move the menu. Use **Edit HUD layout** to drag the minimap frame and the small compass-mascot watermark anywhere over the game; resize the minimap with its bottom-right handle. The watermark follows the minimap by default. The previous objective card has been removed. Click **Done** to save, or **Cancel** to discard changes. The dimming slider changes how dark the game appears behind the menu.

Press Alt+0, Esc, Resume game, or click outside the menu to return to gameplay. The HUD is click-through during gameplay. To quit the tracker, use Alt+0 and Exit tracker, or click the minimized Teyvat Trail taskbar icon and choose Exit tracker (or right-click the icon and close the window). Closing the launcher stops its overlay worker. Native file pickers may appear for imports and exports.

## World map overlay

Open Genshin's full world map. The tracker registers terrain artwork directly against georeferenced visual feature descriptors derived from HoYoLAB's public map tiles. It continuously follows terrain motion through pan and zoom and independently reacquires absolute art matches to correct drift. The live full-map registration does not use teleport waypoint positions or icons. If the match becomes unreliable, markers are hidden until a new confident alignment is available. Green dots indicate unvisited known chests; gray translucent dots indicate collected ones. The surface screen mask hides dark inaccessible map regions without altering saved progress.

In Alt+0 > Overlay, select **World map layer** to match the floor currently displayed in Genshin. The default is Surface. Each named floor and depth is kept separate using original depth, group and floor IDs. Underground/underwater chests are never shown in the surface layer. Floor labels are based on the snapshot's source language; automatic floor identification and underground-specific reference artwork are not yet available. Non-surface views only display dots if the visible terrain can be matched, and surface-only minimap guidance is disabled while a different layer is selected.

Data source: community snapshot of public HoYoLAB map metadata from https://github.com/kxxoling/genshin-map-data (game version 7.3.0, retrieved 2026-12-21). Includes 3,600 explicitly labeled chest points (2,758 surface and 842 other depth/floor records). Puzzle reward records are not counted as chests. Existing IDs remain stable for shared records. The shipped spatial art index contains non-renderable descriptors from 340 map tiles, not complete image tiles. No guarantee of account-specific availability or complete game coverage; unsupported map views fail closed. The map matcher uses screen pixels, not game memory or inputs.

### Oculus markers

The December 21, 2026 HoYoLAB community snapshot supplies 1,692 Oculus coordinates across all eight types. Colored diamonds distinguish the elements; collected markers turn gray. Use Alt+0 > Settings > Choose Oculus types to select visible elements; separately enable or disable chests and oculi. Select the matching map/floor layer for Sea of Bygone Eras, Ancient Sacred Mountain, and Frostmoon (which have separate artwork indexes). The tracker refuses to draw markers without confirmed art alignment; special underground floor artwork is not necessarily in the base map tile snapshot. All collection progress is local, and chest GPS/minimap behavior remains unchanged.

### Clickable chest markers

On an aligned full world map, right-click a visible chest dot to instantly toggle it between Collected and Unvisited. Left-click to open a small status menu beside it. Select Collected, Already collected, Unvisited, Locked or Uncertain. Status changes save immediately to the selected profile; collected dots become translucent gray (or hide if completed markers are disabled). Right-click a visible gray dot to restore Unvisited. If dots overlap, cycle through candidates in the menu. Drag gestures do not open the menu, and map movement, closing the map or clicking elsewhere dismisses it. The full-map marker pixels directly accept mouse input without taking keyboard focus; transparent areas and the minimap remain click-through. A drag beginning directly on a dot may be captured by the overlay; initiate map panning on the artwork between dots. Passive observation is a fallback. No global mouse hook or simulated game input is used.

## Automatic minimap GPS

The minimap tracker now recognizes the visible blue player arrow and matches the surrounding circular terrain directly against an independent HoYoLAB terrain feature index. The verified north-up artwork transform supplies player location and pixels per world unit. The player arrow and moving camera-cone edges are excluded from terrain matching; motion tracking uses mutually visible, contrast-normalized map artwork and masks the entire detected cone when possible. Brief arrow occlusion does not discard a verified terrain lock. A stationary anchor is revalidated instead of expiring solely due to camera rotation. The native cvAutoTrack tracker is a fallback rather than the only source of automatic GPS. GPS markers are suppressed on missing minimap or unverified position; the surface map layer must be selected for surface chest routes. The nearest unvisited chest is selected continuously unless a target is manually chosen. Fixed-direction minimap mode is recommended. Severe terrain changes or regions without reference coverage may still require a new fix, or manual anchoring.

## Navigation

1. In Genshin, set the minimap to fixed north-up. Teleport to a known waypoint on the surface map.
2. Open the dashboard and choose Anchor at waypoint, then select the exact waypoint. The source names are partly Chinese with English region labels. The manual coordinate entry is useful when you have a corresponding known coordinate. Source coordinate conventions may differ, so check the direction against a known nearby landmark first.
3. Under Overlay, use Edit HUD layout to drag the minimap recognition region and target card. Resize the frame to match the circular map precisely. Adjust marker scale and axis inversion if necessary. Move a small known distance and compare the direction and distance against a known coordinate. The default scale is an initial guess, not a validated calibration.
4. Hide the dashboard, return to the game and walk. The overlay matches successive minimap captures and updates the estimated position. An arrow points toward the target. The coordinate plot is not an actual terrain map, and the arrow is a direct bearing. Routes are nearest-neighbor sequences, not terrain-aware.
5. If vision confidence falls, the overlay suppresses navigation. Reanchor when teleporting, changing map layers, changing minimap zoom, or when the direction drifts. Explicitly anchored minimap snapshots are retained to attempt local reacquisition at familiar locations.
6. At a chest, use Alt+1 to record collected or Alt+2 to record already collected after verifying it really is absent. In the dashboard you can also mark locked or uncertain, undo the last mark, and inspect nearby targets. Alt+1/2 require the target to be within the configured confirmation radius and a confident estimated position. The software never infers that a missing chest is necessarily collected.

## Hotkeys

| Key | Action |
|---|---|
| Alt+0 | Menu |
| Alt+1 | Confirm collected marker |
| Alt+2 | Confirm verified missing / already collected marker |
| Alt+3 | Pause or resume overlay |
| Alt+4 | Reanchor from known waypoint |
| Alt+5 | Scan visible quest menu, then review OCR results |

## Quest planner and completion

Open the quest menu in Genshin and press Alt+5. Windows OCR runs locally and presents recognized lines in a review editor. Remove objective text and incorrect lines, keeping only actual quest titles. Import reviewed names, then edit reward and duration estimates or import a CSV with exact quest metadata.

The planner ranks available quests by estimated Primogems per hour, including optional incidental rewards. Completion mode ranks by estimated objectives unlocked per minute. Prerequisites are respected when entered. Unknown reward and duration values are kept unknown. Completed quest records stay in the account profile. No speculative Primogems are credited.

The CSV template has the fields id,name,reward,minutes,status,requires,bonus,unlocks. Use unique IDs, with semicolon-separated prerequisite IDs. Status can be Available, Locked, or Completed. Custom marker import supports id,name,x,y,category,reward. This lets you add Oculi, puzzles and other objectives from a trusted compatible dataset.

The Data & guides tab launches existing community and official resources, including official HoYoLAB, the TH.GL quest database, StarDB, Genshin Map Overlay and Teyvat GPS. Progress is stored under the local **user** folder. Export progress from Navigation for a portable JSON backup. Separate account profiles keep their markers and quests independent.

## Current validation and limitations

- The 3,600 chest records come from the HoYoLAB map snapshot; 991 teleport locations from BetterGI remain available for manual GPS anchoring, not world-map alignment. Chest type and floor metadata are retained where present; the dataset is not an exhaustive verified list or quest/reward catalog. The shared x/z coordinate convention and initial screen configuration require in-game verification. Main-map teleports only are offered as anchors.
- Offline tests cover dataset loading, marker status and profile persistence, nearest-neighbor route ordering, locked quest prerequisites and synthetic minimap translation. The Windows UI, screenshot mechanism and Windows OCR on a synthetic text bitmap were exercised.
- The current artwork alignment was tested on four captured gameplay map views at different zoom and pan positions. Underground view recognition and comprehensive in-game validation remain unverified. OCR is a review-assisted scanner and has no comprehensive quest reward database. No automatic chest-open or missing-chest detection is claimed.
- The app is a functional local implementation, not a verified full completion solution. Global absolute localization, terrain-aware paths, a complete quest/reward/collectible catalog, automatic reward detection, and account synchronization are unfinished.
- A transparent external overlay avoids game injection, game file or memory access, and gameplay automation. This is not an official HoYoverse approval or guarantee of account safety.

## Data sources and licenses

- **Hektin/Genshin-Chests** — https://github.com/Hektin/Genshin-Chests — MIT; original license in data/Hektin-MIT-LICENSE.txt. Legacy data retained for historical compatibility; it is not used for current chest locations. Source attributed to Haktan; underlying game data originates from HoYoLAB.
- **babalae/better-genshin-impact** — https://github.com/babalae/better-genshin-impact — GPL-3.0; original license in data/BetterGI-LICENSE.txt. The teleport dataset BetterGenshinImpact/GameTask/AutoTrackPath/Assets/tp.json was flattened to TSV and the UI translates a subset of common region labels. The original data is also available from that repository. The transformed data remains under GPL-3.0.
- **Deadlock Labs** — https://deadlocklabs.gg/app/ — inspiration for adjustable overlay widgets; no proprietary code, graphics or interface copied. It uses Overwolf; this implementation uses native Win32 and Tk via Python.
- **Genshin Map Overlay** — https://github.com/FlavioForci/GenshinMapOverlay — independent project referenced for workflow and public documentation only; not bundled or modified because a reusable license was not identified.

## Development

OpenCV and NumPy are bundled locally under vendor/vision, with their license files. Run `python -m unittest -v test_engine` from this folder to rerun core tests. `python app.py` runs the dashboard with console diagnostics. Engine and platform modules are separate from UI. Source code is included.
# Experimental cvAutoTrack GPS

The bundled MIT-licensed cvAutoTrack 7.9.5 library captures the Genshin window and attempts to locate the minimap against its embedded reference map. Enable or disable it in Overlay & settings. This uses a separate native worker process and does not send game inputs. Its 2023 embedded map may not recognize current regions or UI changes.

No manual waypoint calibration is required: surface coordinates are converted to the in-game X/Z frame using the published TianLi/Genshin coordinate reference (Genshin Impact Assistant, source/map/extractor/convert.py). Trail waits for two consistent fresh position readings before beginning or reacquiring GPS guidance. The manual anchor and relative tracker remain optional fallback tools. The embedded 2023 reference may not recognize newer regions, and arrow bearing and chest data still require live verification.

Source: https://github.com/GengGode/cvAutoTrack (release 7.9.5), MIT license in `vendor/cvAutoTrack/LICENSE.txt`.


### Nearest three chest edge indicators
Enable or disable **Nearest 3 chest edge glows** in Alt+0 > Settings. The three nearest recorded unvisited chests are shown as soft, translucent jade lights along the game viewport perimeter; the nearest is slightly brighter. Both the core and halo fade linearly with straight-line distance and disappear at 500m. Fewer than three dots appear when fewer than three unvisited chests are in range. The lights are camera-relative (the minimap's pale view cone, not the player arrow), and overlapping bearings receive small separation. Use the Fixed Direction minimap. Lights hide on the world map, in the tracker menu, outside the focused game, or when position/heading is uncertain. The full map can also establish a position from a stable blue player arrow in an aligned map; local minimap tracking continues after closing the map. Distances are straight-line world distances, not terrain-aware routes. The indicators never interact with the game or automatically mark chests.

The minimap trail preserves canvas items between frames and uses short render-only interpolation, with a small tie-break hysteresis for nearly equal nearest chests. Position validation and collection distances remain unsmoothed. Edge indicators are soft radial jade orbs with a bright center and larger halo; their opacity still uses the measured distance and all visibility ends at 500m.

### Shrines of Depths (HoYoLAB live map, 2026-12-24)
72 official map points from map ID 2, point list parent 186, restricted to labels 8, 9, 212, 411, 509, 577, 703 and 835. Counts independently matched the official English category tree (10/10/10/10/8/10/7/7). Coordinates are unrounded x_pos/y_pos; icon_sign, group_id, floor_id, area_id and z_level are retained. Official endpoints: https://sg-public-api-static.hoyolab.com/common/map_user/ys_obc/v2/map/label/tree?map_id=2&app_sn=ys_obc&lang=en-us and https://sg-public-api-static.hoyolab.com/common/map_user/ys_obc/v3/map/point/list?map_id=2&label_ids=186&app_sn=ys_obc&lang=en-us . Gold shrine icons use the same art-based alignment as chest and oculus markers. Right-click to mark collected; filters under Alt+0; minimap guidance defaults to chests, with shrine-only and combined modes available.

### Minimap moving-alignment update
Tracking trusts translation for fixed-north artwork unless zoom/rotation is independently supported; keyframes are retained until displacement warrants renewal. Completed GPS jobs use actual capture time and captured keyframe count, with a direct motion measurement to the current frame when overlap allows. Adjacent official tiles can jointly establish a geographically consistent fit. Conflicting absolute fixes must be confirmed by another coherent reading before markers can jump; while conflicting, guidance is withheld rather than guessed.


## Building the Windows release

Use Windows x64 and the full Python 3.13 installation with Tkinter. From the repository root:

    py -3.13 -m pip install --target app/vendor/vision -r requirements.txt

Optional native fallback: obtain the cvAutoTrack 7.9.5 Windows DLL from its upstream release and place it in app/vendor/cvAutoTrack/. Verify upstream integrity; the fallback is optional for artwork tracking but the full packaged self-test requires the DLL.

    py -3.13 -m unittest discover -s app -p test_engine.py -v

Build and test using PowerShell:

    ./tools/build.ps1

The script creates dist/TeyvatTrail.exe, which can be run independently of Python. Do not commit generated runtimes, private progress, credentials, screenshots or binaries.

## Notices

This repository is an unofficial fan project. The distribution is not endorsed by HoYoverse and is not guaranteed to comply with the game's terms. No gameplay automation, game process memory access, or game input injection is used. The app may display inaccurate markers or omit markers where the artwork cannot be aligned; always verify in-game. No game recordings, complete map tiles, account data or private progress are included. Third-party license notices apply to their respective components; public source availability alone does not grant a separate license to the original app code.
