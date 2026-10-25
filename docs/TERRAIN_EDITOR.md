# Terrain editor

Open an imported terrain folder in the Tkinter desktop editor:

```powershell
./.venv/Scripts/python.exe -B scripts/terrain_editor.py artifacts/abkhazia
```

Omit the folder to choose it with **Open terrain folder**. An installed package also supports `python -m warno_ag.terrain_editor`. Use the existing project environment with Pillow and PyYAML installed. Tkinter is included in the standard Windows Python installer; on Linux it also needs the operating system's Tk package and a desktop display. No WARNO installation or network access is needed to edit/export.

The editor reads `geodata.json`, `surface/surface.png`, `heightmap/heightmap.png` and `surface/strategic-grid-cells.json` from the geographic importer. Without a report, it also accepts those three asset filenames directly in the selected folder and infers dimensions from the complete cells list. Abkhazia's grid is 121 columns × 95 rows. Row zero is north; column zero is west. Legacy southwest-origin inputs require migration before opening.

The image fills the native world rectangle. New folders default to **2×2 render tiles**, each 655,360 native units, giving world bounds `[0, 0, 1310720, 1310720]`. These render tiles are separate from the editing cells. The full imported grid covers that world rectangle, stretching the imported region to fit; this does not preserve a geographic 1,500 m cell scale in native movement units. You can change the render-tile width/height in the sidebar for a new folder. This also rescales authored positions. A reopened export retains its world geometry, including any smaller strategic-grid bounds.

Select the active layer with the radio buttons. Only that layer tints the map. Click a cell to select it; **Ctrl + click** adds cells for strategic terrain and roads. An ordinary click replaces the selection. Use Fit/+/− or Ctrl + wheel to zoom, scrollbars/wheel to scroll, Shift + wheel to scroll horizontally, and middle-button drag to pan. Selected cells have orange/white borders.

| Layer | Editing behavior | Tint |
| --- | --- | --- |
| influence | Pact/NATO sets an entry at the cell centre, always value `0.3`; None removes it | Red/blue |
| flags | Pact/NATO sets ownership, capture score defaults to `20`, hold score to `2`; None removes the flag | Red/blue |
| labels | Letters, numbers and spaces; empty text removes the label | Dark gray |
| strategic_grid | Select a terrain from the dropdown for all selected cells | Water blue, plains yellow, forest green, urban black, semiurban brown |
| road | Road/No road applies to all selected cells | Dark gray for road |
| waypoints | Unique lowercase snake_case name; empty text removes the waypoint | Dark gray |

Side radio buttons and the terrain dropdown apply immediately. For text and scores, use **Apply to selection** or Enter. Pending edits also apply before switching cells/layers or exporting. Invalid values keep the current selection so you can correct them. Road edits containing water are rejected as a whole. Changing terrain to water removes its road flag.

Generated flag IDs/names use their cell (`flag_r12c34`, `Flag r12c34`). Generated label IDs also use their cell; English text comes from the input and Russian text is `NA`. Existing IDs, names, label sizes and positions are retained when possible; editing label text sets its Russian text to `NA`. If several existing entries occupy one cell, applying an edit replaces them with one entry; removing clears all entries of that layer in that cell. Unedited entries, entries outside the strategic grid, and other map fields such as markers are preserved. Waypoint names cannot duplicate flag or waypoint IDs.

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

Run the focused checks with:

```powershell
./.venv/Scripts/python.exe -m unittest discover -s tests -p test_terrain_editor.py -v
```

Desktop tests create a hidden Tk window; a headless environment can run the document-model tests with `python -m unittest discover -s tests -p test_terrain_editor.py -k TerrainProjectTests`.
