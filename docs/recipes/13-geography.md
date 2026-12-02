# 13. Terrain, OSM, heightmaps and scenery

[Recipe index](../RECIPES.md) · [Русская версия](13-geography.ru.md) · [Local files and renderer details](13-local-geodata.md)

## Basic procedure: import another geographic rectangle

Run from the repository root in the prepared Python environment:

```powershell
./.venv/Scripts/python.exe -B -m warno_ag geodata-import 32.45 44.28 34.15 45.55 artifacts/my-geodata-01 --cache artifacts/geodata-cache --resolution 2048 --surface-size 4096 --elevation-ceiling-m 1200 --zoom 12
```

Replace the four coordinates with **west longitude, south latitude, east longitude, north latitude**. This example selects a rectangle only; it is not a campaign position. The output directory must be new. The cache can be reused for matching source downloads.

### Import a 101 × 101 grid from a northwest corner

Provide a map name and a quoted northwest coordinate in **degrees and decimal minutes**:

```powershell
./.venv/Scripts/python.exe -B -m warno_ag geodata-import-nw-corner my-map "N 43°10.047’, E 040°26.556’"
```

The command keeps that northwest corner fixed and derives the southeast corner by extending **101 cells of 1,500 m east and south**, for a **151.5 km × 151.5 km** rectangle. It uses a spherical equidistant cylindrical measurement at the completed rectangle's centre latitude; ground distances vary slightly across the area. The resulting grid always has **101 columns × 101 rows**. The supplied coordinate is the outer northwest boundary; `grid_coordinates.json` contains cell centres.

It writes a new directory at `artifacts/my-map`, using the same cache, download/render pipeline, settings and coordinate syntax as the two-corner command below. Derived bounds must satisfy the same coordinate and 3° limits; an import that crosses the antimeridian or exceeds those limits is rejected before downloads.

### Import from two pasted corners

For coordinates in **degrees and decimal minutes**, quote each latitude/longitude pair:

```powershell
./.venv/Scripts/python.exe -B -m warno_ag geodata-import-corners my-subregion "N 43°42.257’, E 039°07.450’" "N 42°00.991’, E 040°45.879’"
```

This converts degrees and minutes using `degrees + minutes / 60`, applies negative signs for `S` and `W`, and determines west/south/east/north from the two opposite corners. Either corner may come first; NW/SE and NE/SW pairs both work. Use latitude first, then a comma and longitude, with hemisphere prefixes `N`/`S` and `E`/`W`. Straight apostrophes (`'`), prime marks (`′`), and curly apostrophes (`‘` or `’`) are accepted as minute marks. Minutes must be at least 0 and less than 60.

`my-subregion` names a new output directory under `artifacts/`. Start the name with a letter or digit and use only letters, digits, underscores and hyphens. The command implicitly uses these settings:

```text
destination:           artifacts/my-subregion
--cache:               artifacts/geodata-cache
--resolution:          2048
--surface-size:        4096
--elevation-ceiling-m: 1200
--zoom:                12
```

The two-corner command preserves the entire supplied rectangle and divides it into **101 columns × 101 rows**. Cell distances depend on the rectangle's size; it no longer trims the east or south edges to whole 1,500 m cells. Use `geodata-import-nw-corner` for fixed 1,500 m cells.

The heightmap, surface and terrain cells all use the same rectangle. `geodata.json.bounds_wgs84` records its bounds, and `geodata.json.render.grid_dimensions` records the fixed dimensions. Trimming metadata (`strategic_grid`) is no longer emitted. Cells are zero-indexed, with row 0 at the north and column 0 at the west. Campaign world/profile geometry still controls how the imported rectangle maps to native game units.

The same importer performs the downloads and rendering, produces the same reports, and requires a new output directory. Coordinate format and rectangle bounds are validated before downloads. The rectangle must have nonzero width and height, span no more than **3° on either axis**, and stay within the coordinate limits below. For example, pairing the first corner above with `N 42°00.991’, E 042°45.879’` is rejected because the longitude span is approximately **3.640483°**. Use `geodata-import` when you need to choose different settings.

The command downloads selected Copernicus elevation tiles and a Geofabrik OSM extract, then renders source assets locally. It does not install or create a complete campaign. Geographic generation needs the framework environment and network access; baking the result into a campaign also needs WARNO's supplied tools.

Main outputs:

| Output | Use |
| --- | --- |
| `heightmap/heightmap.png` | 16-bit game-oriented height raster |
| `surface/surface.png` | RGB map texture |
| `surface/strategic-grid-cells.json` | Preliminary terrain and strategic road flags across the 101×101 grid |
| `grid_coordinates.json` | Decimal WGS84 latitude/longitude at each terrain cell's centre, indexed by row and column |
| `osm/source.gpkg` | Downloaded vector features |
| `dem/dem-source.tif` | Joined elevation source |
| `surface/tile-mosaic.png` | Rendered map preview/mosaic |
| `geodata.json` and component reports | Actual paths, bounds, source hashes and attribution |

All three import commands write `grid_coordinates.json` in the output directory and record its relative path in `geodata.json.grid_coordinates`. It uses the fixed 101×101 dimensions and the imported geographic bounds. Read `cells[row][column]` to retrieve an object with numeric `latitude` and `longitude` fields in decimal degrees:

```python
import json
from pathlib import Path

grid = json.loads(Path('artifacts/my-subregion/grid_coordinates.json').read_text(encoding='utf-8'))
centre = grid['cells'][row][column]  # Supply zero-based row and column indices.
latitude, longitude = centre['latitude'], centre['longitude']
```

Row 0 is the northernmost row, column 0 is the westernmost column, and coordinates refer to cell centres. Southern latitudes and western longitudes are negative. The file also contains `crs`, `bounds_wgs84`, `dimensions`, `raster_origin` and `index_base` metadata.

## Basic procedure: use the images in your campaign

1. Copy the generated heightmap and surface into `campaigns/my-campaign/artwork/`.
2. Update their relative file paths under `world.yaml.heightmap` and `surface`.
3. Retain consistent world/profile geometry and choose a **new matching map name** in `world.yaml.map_name` and `profile.yaml.strategic_map.map_name` when changing baked source.
4. Update georeference from the import report if present. Reposition flags, labels, units, airfields, reserve points and waypoints for the new geography.
5. Replace or clear old scenery objects; they do not move with the raster.
6. Rebuild terrain cells and roads as described below. Old movement rules do not follow the new image.
7. Check, build and inspect orientation, coast, movement and heights in a new campaign.

```yaml
# Inside world.yaml; retain the remaining required world fields
heightmap:
  file: artwork/heightmap.png
  max_altitude_lbu: 22
surface:
  file: artwork/surface.png
```

```powershell
./.venv/Scripts/python.exe -B scripts/campaign.py check campaigns/my-campaign --game $game --output artifacts/geography-check-01
```

New imported images are **north-up**, with a **northwest** origin: columns increase eastward along native x, and rows increase southward along native y. Use the generated surface, heightmap and cells together without flipping them. Releases through 1.1.0 incorrectly emitted south-up geography; old projects need an explicit coordinated migration, not another flip on new imports. Legacy `raster_origin: southwest` is still readable and is never silently migrated. Camera orientation does not transform source pixels.

## Three independent map products

| Product | Controlled by | Mechanical effect |
| --- | --- | --- |
| Visible colors/roads | `world.surface.file` | Map appearance |
| Height and buildings/trees | `world.heightmap`, `world.objects` | Rendered terrain and point scenery |
| Movement terrain/roads | `map.strategic_grid` | Native terrain/road classification |

The geographic importer flags cells traversed by motorway, trunk, and primary roads, including their links. Water cells take precedence. The [terrain editor](../TERRAIN_EDITOR.md) can edit the imported grid, roads, influence, flags, labels and waypoints over the surface image and export `world.yaml`/`map.yaml` with randomized cell-based scenery. You can author other point placements in `world.objects`. See the [local renderer details](13-local-geodata.md) for the classification rules.

## Import command settings

| Argument | Default / limits | Effect |
| --- | --- | --- |
| west/south/east/north | Required four finite degrees | Ordered WGS84 rectangle; longitude −180…180, latitude strictly within −85…85, ≤3° per axis |
| destination | Required new directory | Complete import output |
| `--cache` | Required directory | Reusable raw downloads and source receipts |
| `--resolution` | 2048; integer 128–8192 | Square heightmap resolution |
| `--surface-size` | 4096; integer 512–8192 | Square surface resolution |
| `--elevation-ceiling-m` | 1600; finite 1–10000 m | Elevation normalization/clipping ceiling |
| `--zoom` | 12; integer 8–13 | Local web-map-style rendering detail |
| `--road-detail` | `auto`, `major`, `arterial`, or `all` | Road detail on the surface image |

The intermediate tile mosaic cannot exceed 48,000,000 pixels. Elevation selection is limited to 1–16 public tiles, each download ≤300,000,000 bytes; the OSM archive limit is 500,000,000 bytes and its GeoPackage ≤700,000,000. The importer selects one regional OSM extract: [coverage and cache limitations](13-local-geodata.md#download-coverage-and-cache).

Resolution and zoom change image detail, not the number or size of movement cells. High zoom can hit the intermediate-pixel limit even if final surface resolution stays 4096.

## World geometry and height controls

World root requires schema `agf-world/v1`, `id`, `map_name`, `bounds`, `render_cases`, `raster_axes`, `heightmap`, `surface`, `objects`. The [file reference](../YAML_REFERENCE.md#16-worldyaml) gives a complete declaration.

| Field | Values / rule |
| --- | --- |
| `id` | Unique lowercase identifier |
| `map_name` | Latin letter first, then letters/digits/underscores; same in profile |
| `bounds` | `[0,0,max_x,max_y]`, positive extents |
| `render_cases` | Positive integer width/height; each spans 655360 native units |
| `raster_axes` | `columns_x_rows_y` |
| `heightmap.file` | Campaign-relative 16-bit grayscale PNG, each axis 2–8192 |
| `heightmap.max_altitude_lbu` | Finite >0 and strictly <5000/215 |
| Height alternative | `samples` rectangular normalized grid ≥2×2, values 0…1; `resolution: [width,height]` 2–8192; same maximum altitude |
| `surface.file` | Opaque RGB PNG/WebP, each axis 2–8192 |
| `objects` | Explicit list, `[]` allowed |

Do not mix file and inline height samples. Native extent must equal render-case count ×655360 on each axis. A 2×2 map is `[0,0,1310720,1310720]`; the playable region may be a smaller rectangle. This render-case count is unrelated to 101×101 AP cells or the image pixel size.

The maximum raster value reaches `max_altitude_lbu ×215` native units. Terrain must stay strictly below the 5000-unit strategic overlay. Increasing the DEM normalization ceiling reduces relative heights; lowering it raises contrast but clips peaks. Changing the world maximum changes absolute rendered altitude. Inspect both; do not raise the whole map to create mountain contrast.

Optional `georeference` requires `crs: EPSG:4326`, geographic bounds, `elevation_ceiling_m` 1–10000, 64-character lowercase source SHA256, and `raster_origin: northwest`. Use the DEM source hash from the report. This records provenance and mapping, not automatic unit relocation.

For an unrotated geographic/world rectangle, coordinate conversion is:

```text
x = min_x + (longitude - west) / (east - west) * (max_x - min_x)
y = min_y + (north - latitude) / (north - south) * (max_y - min_y)
```

Check recognizable corner landmarks before assigning many placements. Longitude/latitude widths do not represent equal physical distances; choose a sensible extent/aspect ratio for the selected area.

## Movement cells and roads

`map.yaml.strategic_grid` needs dimensions `{width,height}`, bounds and default_terrain. Optional `cells` must enumerate **every** row/column exactly once if present. Cell optional ID is `r<row>c<column>`; terrain defaults to default_terrain, road defaults false.

```yaml
strategic_grid:
  dimensions: {width: 4, height: 3}
  bounds: [100000, 100000, 152000, 139000]
  default_terrain: StrategicPlain
```

With cells omitted this creates a uniform logical grid. This is a structural example; for your map keep bounds inside playable_bounds and match profile dimensions. Its physical 13000-unit logical cells are deliberately independent of PNG resolution.

Supported terrain: `StrategicPlain`, `StrategicForest`, `StrategicSemiUrban`, `StrategicUrban`, `StrategicWater`. A complete cell entry can add `road: true`, except on blocking water. There is no public `StrategicMountain` or arbitrary per-edge road-cost field. Relief is a separate visible product.

Native AP raster size follows full map extent and the fixed 13000-unit step. Authored logical cells are projected onto it. All geographic import commands produce a 101×101 full-rectangle preliminary grid. This grid cannot be pasted unchanged into an arbitrarily sized playable grid. Select/resample the intended region and renumber rows/columns, or deliberately adopt a whole-map grid and matching profile/playable geometry. [A copyable whole-map import procedure](13-local-geodata.md#use-the-generated-whole-map-cells) is provided for that case.

## Place buildings and trees

Export `scenery.csv` through the catalog command. Add explicit instances under world.objects:

```yaml
- id: town_building_01
  asset: your_registered_point_asset
  position: [877500, 331500]
  rotation_degrees: 90
  scale: 1
  ground_offset_lbu: 0
```

Replace the asset with a supported registered point scenery name. Each object needs a unique lowercase ID, in-bounds position, finite rotation 0–360, finite positive scale and finite ground offset. Set normal ground offset to 0: engine terrain adaptation supplies height; adding sampled terrain height again can float the object above ground.

Repeat distinct instances for denser settlements/forests and reconcile their movement-cell types. Arbitrary native scenery patterns are not exposed as point objects. Scenery generation does not automatically infer high-rise districts, tactical urban density or road movement from the picture.

In scenery.csv, supported point registrations have descriptor_class
`TSceneryDescriptorModel3D`, `TSceneryDescriptorMultiState`,
`TSceneryDescriptorMultiLOD`, or `TSceneryDescriptorImpostor`. Select one of
these classes rather than an unrelated pattern/graph registration.

## Troubleshooting

Mirrored/upside-down map: releases through 1.1.0 emitted a known south-up reflection. New imports are north-up; check `raster_origin` and do not flip them again. For a legacy map, migrate surface, heightmap, movement rows/bounds and all geographic placements together; a camera rotation alone cannot repair a reflection. Water movement mismatch: review preliminary masks and manually correct cells. Old scenery in a new region: replace object positions and other campaign placements. Cache-source mismatch: change matching map_name in world/profile and use a new build output. Floating scenery: use ground offset rather than adding terrain twice. Flat/overlay-crossing mountains: distinguish normalization ceiling from absolute world altitude. For local GeoTIFF/OSM files and exact renderer layers continue with [the advanced input guide](13-local-geodata.md).
