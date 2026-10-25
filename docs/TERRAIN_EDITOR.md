# Terrain editor

Open an imported terrain folder in the Tkinter desktop editor:

```powershell
./.venv/Scripts/python.exe -B scripts/terrain_editor.py artifacts/abkhazia
```

Omit the folder to choose it with **Open terrain folder**. An installed package also supports `python -m warno_ag.terrain_editor`. Use the existing project environment with Pillow and PyYAML installed. Tkinter is included in the standard Windows Python installer; on Linux it also needs the operating system's Tk package and a desktop display. No WARNO installation or network access is needed to edit/export.

The editor reads `geodata.json`, `surface/surface.png`, `heightmap/heightmap.png` and `surface/strategic-grid-cells.json` from the geographic importer. Without a report, it also accepts those three asset filenames directly in the selected folder and infers dimensions from the complete cells list. New campaign imports use 101 columns × 101 rows. Row zero is north; column zero is west. Legacy southwest-origin inputs require migration before opening.

The image fills the native world rectangle. New folders default to **2×2 render tiles**, each 655,360 native units, giving world bounds `[0, 0, 1310720, 1310720]`. These render tiles are separate from the editing cells. The full imported grid covers that world rectangle, stretching the imported region to fit; this does not preserve a geographic 1,500 m cell scale in native movement units. You can change the render-tile width/height in the sidebar for a new folder. This also rescales authored positions. A reopened export retains its world geometry, including any smaller strategic-grid bounds.

Select the layer to edit with the radio buttons. The checkbox next to each layer controls its map visualization independently; all layers start visible. Markers and tints can appear together in the same cell. Click a cell to select it; **Ctrl + click** toggles it in the selection. **Ctrl + drag** adds every cell crossed until release, including cells between mouse updates. Once the drag crosses into another cell, its starting cell is selected too. An ordinary click replaces the selection. Multiple cells can be selected on any layer; terrain and roads support bulk edits, while other layers require one selected cell to edit. Use Fit/+/− or Ctrl + wheel to zoom, scrollbars/wheel to scroll, Shift + wheel to scroll horizontally, and middle-button drag to pan. Selected cells have orange/white borders.

| Layer | Editing behavior | Visualization |
| --- | --- | --- |
| influence | Pact/NATO sets an entry at the cell centre, always value `0.3`; None removes it | Red/blue |
| flags | Name, ownership, capture score (default `20`) and hold score (default `2`); creates matching influence; None removes the flag | Red/blue **F** on white at bottom right |
| labels | Letters, numbers and spaces; empty text removes the label | Black **L** on white at bottom left |
| strategic_grid | Select a terrain from the dropdown for all selected cells | Water blue, plains yellow, forest green, urban black, semiurban brown |
| road | Road/No road applies to all selected cells | Black **+** at the centre |
| waypoints | Unique lowercase snake_case name; empty text removes the waypoint | White **W** at top left |
| aviation | Select an airbase, then click an empty cell to move it; assigned wings appear in the selection details | Faction-colored **A** on white at top centre |
| army | Select a deployment, then click an empty land cell to move it | Faction-colored **U** on white at top centre |
| airfields | An alternate view of the same aviation airbases; editing either view updates the same position | Faction-colored **AF** on white at bottom centre |

Use **Load campaign…** to choose the folder containing `aviation.yaml` and `deployments.yaml`. The current terrain remains open, allowing placements from an existing campaign to be reviewed against a new import. If no terrain is open, the editor also opens the campaign's world/map and terrain images. Loading placements does not modify the campaign files.

The two scrollable placement lists contain ground deployments and airbases, each with its side and ID. **Invalid placement** contains entries outside the strategic grid, army units on water, and entries sharing a cell with another deployment or airbase. Airbases may be placed on water. All other entries appear under **Valid placement**. Selecting a valid entry centres the map on its cell. With army selected, both lists show only army units; with aviation or airfields selected, they show only airbases. Other layers show both categories. The lists refresh after layer changes, moves, terrain edits and world geometry changes.

Select an entry from either list to activate its layer, or click an occupied cell on the corresponding layer to select it. The airbase details list all assigned wing IDs; wings inherit the airbase position and retain their existing assignments. Click an empty cell to move the selected deployment or airbase to its centre. Moves onto occupied cells and army moves onto water are rejected. **A** and **AF** are independent visibility controls for the same airbase, which appears once in the placement lists. If overlapping airbase/army markers are visible, their top markers are offset so both can be seen.

Side radio buttons and the terrain dropdown apply immediately. For text and scores, use **Apply to selection** or Enter. Pending edits also apply before switching cells/layers or exporting. Invalid values keep the current selection so you can correct them. Road edits containing water are rejected as a whole. Changing terrain to water removes its road flag.

Flag IDs use their cell (`flag_r12c34`); the **Name** field sets the English objective name, with Russian text `NA`. A blank name preserves the existing name or defaults to `Flag r12c34`. Placing or editing a flag creates or updates one influence source at the flag position, with the same owner and value `0.3`. Removing a flag leaves its influence source; edit the influence layer separately to change territorial control. Generated label IDs also use their cell; English text comes from the input and Russian text is `NA`. Existing IDs, names, label sizes and positions are retained when possible; editing label text sets its Russian text to `NA`. If several existing entries occupy one cell, applying an edit replaces them with one entry; removing clears all entries of that layer in that cell. Unedited entries, entries outside the strategic grid, and other map fields such as markers are preserved. Waypoint names cannot duplicate flag or waypoint IDs.

**Export** writes a snapshot of the current edits into the selected folder. The first available matching pair is used: `world.yaml`/`map.yaml`, then `world-1.yaml`/`map-1.yaml`, etc. A pair is occupied if either filename exists. Existing files are never overwritten. Reopening the folder loads the highest-numbered complete pair; numbered files are revisions, so select the intended pair and rename/copy it to the unsuffixed filenames when incorporating it into a campaign. YAML comments/formatting are not retained.

Each export replaces `world.objects` with newly generated random scenery:

| Terrain | Objects per cell | Road behavior |
| --- | --- | --- |
| StrategicForest | 9 trees, randomly chosen from the six Douglas/Hornbeam assets | No trees if the cell has a road |
| StrategicUrban | 9 buildings from the specified urban asset list | Buildings also generated with a road |
| StrategicSemiUrban | 3 buildings from the specified farm/habitation list | Buildings also generated with a road |
| StrategicPlain / StrategicWater | None | — |

Each object has a unique cell-based ID, a random position inside its cell, random orientation, scale `1.0`, and ground offset `0`. Repeated exports reroll scenery. Export runs in the background, so you can continue editing; edits made after export starts belong to the next export. You are prompted before closing/opening another folder with unexported edits.

The two YAML files are terrain/map authoring inputs, not a complete campaign. Empty flags/influence are allowed in drafts; campaign compilation requires nonempty lists and compatible flag ownership/influence. New worlds use `AGF_<folder_name>` as the map name and maximum altitude `22.3255814` LBU. Before building, synchronize the campaign profile's map name, dimensions, world/playable bounds, deployments and references. World image paths are relative to the terrain folder; update them if you move the YAML/images into campaign artwork. Keep the imported geographic attribution with distributed assets. See [the geography recipe](recipes/13-geography.md) and [YAML reference](YAML_REFERENCE.md).

## Export directly to an existing campaign

Use **Export to campaign…** and select a campaign folder containing `campaign.yaml`, `profile.yaml`, `map.yaml` and `world.yaml`. Clone a campaign template first when creating a new campaign. This action updates the selected campaign directly; it does not require a separate numbered terrain export.

The action copies the terrain images into `artwork/`, writes their campaign-relative paths, exports the map/world, updates `GEODATA.json`, and synchronizes the profile's dimensions, full bounds, playable bounds and render cases. It retains the campaign identity, rosters, deployment settings, air wings, AI orders and other campaign settings. Once a campaign is loaded, this button targets that folder and also updates moved deployment and airbase positions in `deployments.yaml` and `aviation.yaml`, preserving their other fields and wing assignments. Position changes participate in the same backup and rollback as terrain files. Campaign files changed externally since loading must be reloaded before exporting. Ordinary **Export** saves the terrain YAML pair and leaves unit moves unsaved. Campaign export and campaign compilation require **101×101** map/profile grids and check that AI-zone centers sample inside their own zones on the native 13,000-unit movement grid. A smaller render extent or playable rectangle can fail this check even with 101×101 dimensions. The standard full 2×2 world extent is supported.

When importing a separate terrain folder, existing campaign flags, labels, influence sources, waypoints and markers are retained. Incoming entries update matching IDs; flags, labels and influence can also update an existing entry in the same cell. Existing flag/label IDs survive those updates, so victory and route references remain valid. Automatically generated flag names also retain an existing campaign flag's display name. New non-English map/victory strings receive `NA` localization placeholders, preserving required markup and placeholders. To delete existing map entries explicitly, open the campaign folder itself, remove them in the editor, and export back to that campaign; update any referencing AI/victory rules before building.

Before every campaign export, a **Campaign objectives** dialog opens with the existing settings prefilled. Select the defender (NATO/Pact), which sets `victory.time_limit`; the Pact capture objective from NATO-owned flags; the NATO capture objective from Pact-owned flags; turns (at least 2); and score to win (positive integer). Choices show names and IDs from the merged export map. Both sides need at least one owned flag. Cancel leaves campaign files untouched. Confirmed settings update `campaign.yaml` in the same backup/rollback transaction as terrain, and new objective localization keys receive `NA` placeholders. Existing AI orders and briefing prose still require separate review when objectives or duration change.

Scenery generation for campaign export is deterministic for a given terrain grid, roads and world bounds. A content-derived map name is written to both the world and profile. Repeating an unchanged export reuses that name; changed scenery, terrain rules, images or world geometry produce a new name to avoid stale bake caches. Ordinary **Export** continues to generate random scenery on each numbered snapshot.

Existing files that change are backed up under `.terrain-export-backups/<export-id>/`, including the original images. `manifest.json` lists replaced and newly created files. Files are staged before replacement and restored if replacement fails. An export also stops if campaign files change while it is being prepared. Backup/staging folders are ignored by this repository's Git configuration.

`terrain-export.json` records the map identity, changed files, backup location and placements requiring review. Geographic/native bounds changes flag existing placements; positions outside the new grid and ground units/objectives on water are also flagged. Loaded deployment/airbase overlaps appear in the review. The editor displays this review notice on completion. Unedited coordinates are retained for manual review. Read the report, review placements and references, then run the campaign check/build and test a fresh campaign on both sides. This export does not compile, install or launch WARNO.

Run the focused checks with:

```powershell
./.venv/Scripts/python.exe -m unittest discover -s tests -p test_terrain_editor.py -v
```

Desktop tests create a hidden Tk window; a headless environment can run the document-model tests with `python -m unittest discover -s tests -p test_terrain_editor.py -k TerrainProjectTests`.
