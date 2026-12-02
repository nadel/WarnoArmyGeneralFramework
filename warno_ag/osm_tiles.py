"""Render reproducible OSM-derived raster tiles for authored offline maps.

Input is an OSM GeoPackage extract licensed under ODbL. This module renders
its own web-map-style PNG tiles and a north-up game surface. It never scrapes
OpenStreetMap Foundation's public tile servers for offline use.
"""
import hashlib
import json
import math
from pathlib import Path
import sqlite3
import struct
import tempfile

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFont
import rasterio
from rasterio.enums import Resampling
from rasterio.features import rasterize
from rasterio.transform import from_bounds
from rasterio.warp import reproject
from shapely import wkb
from shapely.geometry import box


EARTH_RADIUS = 6378137.0
WEB_EDGE = math.pi * EARTH_RADIUS
TILE_SIZE = 256
MIN_ZOOM = 8
MAX_ZOOM = 13
MAX_RENDER_PIXELS = 48_000_000
ROAD_DETAIL_MODES = ('auto', 'major', 'arterial', 'all')
MOUNTAIN_PLAIN_SLOPE_DEG = 8.0
MOUNTAIN_SEMIURBAN_SLOPE_DEG = 10.0


def _sha256(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _web_pixel(lon, lat, zoom):
    side = TILE_SIZE * (1 << zoom)
    latitude = math.radians(max(-85.05112878, min(85.05112878, lat)))
    return ((lon + 180) / 360 * side,
            (1 - math.asinh(math.tan(latitude)) / math.pi) / 2 * side)


def _gpkg_geometry(blob, bounds):
    if not blob or blob[:2] != b'GP':
        return None
    flags = blob[3]
    if flags & 1 != 1:
        raise ValueError('OSM GeoPackage requires little-endian geometry')
    envelope = (flags >> 1) & 7
    envelope_size = {0: 0, 1: 32, 2: 48, 3: 48, 4: 64}.get(envelope)
    if envelope_size is None:
        raise ValueError('Unknown GeoPackage geometry envelope')
    if envelope_size:
        min_x, max_x, min_y, max_y = struct.unpack_from('<4d', blob, 8)
        if max_x < bounds[0] or min_x > bounds[2] or max_y < bounds[1] or min_y > bounds[3]:
            return None
    return wkb.loads(blob[8 + envelope_size:])


def _table_exists(database, table):
    row = database.execute(
        "SELECT 1 FROM sqlite_master WHERE type IN ('table', 'view') AND name = ?",
        (table,)).fetchone()
    return row is not None


def _primary_key_column(database, table):
    columns = database.execute('PRAGMA table_info("' + table + '")').fetchall()
    for _, name, _, _, _, pk in columns:
        if pk == 1:
            return name
    return None


def _rows(database, table, bounds, *, fclasses=None):
    if not _table_exists(database, table):
        return
    if fclasses is not None and not fclasses:
        return
    rtree = f'rtree_{table}_geom'
    pk = _primary_key_column(database, table) if _table_exists(database, rtree) else None
    clauses = []
    params = []
    if pk is not None:
        clauses.append('r.maxx >= ? AND r.minx <= ? AND r.maxy >= ? AND r.miny <= ?')
        params.extend((bounds[0], bounds[2], bounds[1], bounds[3]))
    if fclasses is not None:
        ordered = tuple(sorted(fclasses))
        placeholders = ', '.join('?' for _ in ordered)
        column = 't.fclass' if pk is not None else 'fclass'
        clauses.append(f'{column} IN ({placeholders})')
        params.extend(ordered)
    where_sql = f"WHERE {' AND '.join(clauses)} " if clauses else ''
    if pk is not None:
        query = (f'SELECT t.geom, t.fclass, t.name FROM "{table}" AS t '
                 f'JOIN "{rtree}" AS r ON t."{pk}" = r.id '
                 f'{where_sql}'
                 f'ORDER BY t."{pk}"')
    else:
        query = f'SELECT geom, fclass, name FROM "{table}" {where_sql}ORDER BY rowid'
    cursor = database.execute(query, params)
    for blob, kind, name in cursor:
        geometry = _gpkg_geometry(blob, bounds)
        if geometry is not None and not geometry.is_empty:
            yield geometry, kind, name


def _parts(geometry):
    if geometry.geom_type in ('Polygon', 'LineString', 'Point'):
        yield geometry
    elif hasattr(geometry, 'geoms'):
        for child in geometry.geoms:
            yield from _parts(child)


def _draw_polygon(draw, geometry, project, color):
    for part in _parts(geometry):
        if part.geom_type == 'Polygon':
            points = [project(x, y) for x, y in part.exterior.coords]
            if len(points) >= 3:
                draw.polygon(points, fill=color)


def _draw_line(draw, geometry, project, color, width):
    for part in _parts(geometry):
        if part.geom_type == 'LineString':
            points = [project(x, y) for x, y in part.coords]
            if len(points) >= 2:
                draw.line(points, fill=color, width=width, joint='curve')


def _web_dem(source, transform, shape):
    data = np.zeros(shape, dtype='float32')
    with rasterio.open(source) as dem:
        reproject(rasterio.band(dem, 1), data, src_transform=dem.transform,
                  src_crs=dem.crs, src_nodata=dem.nodata,
                  dst_transform=transform, dst_crs='EPSG:3857', dst_nodata=0,
                  resampling=Resampling.bilinear)
    np.nan_to_num(data, copy=False, nan=0, posinf=0, neginf=0)
    np.maximum(data, 0, out=data)
    return data


def _dem_slope_degrees(dem, top_tile, zoom):
    metres_per_pixel = 2 * WEB_EDGE / (TILE_SIZE * (1 << zoom))
    north_m = WEB_EDGE - top_tile * TILE_SIZE * metres_per_pixel
    rows = np.arange(dem.shape[0], dtype='float64')
    y_m = north_m - (rows + 0.5) * metres_per_pixel
    lat_rad = 2.0 * np.arctan(np.exp(y_m / EARTH_RADIUS)) - math.pi / 2.0
    ground_m_per_px = metres_per_pixel * np.cos(lat_rad)
    gy, gx = np.gradient(dem)
    slope_deg = np.degrees(
        np.arctan(np.hypot(gx / ground_m_per_px[:, None], gy / ground_m_per_px[:, None]))
    ).astype('float32')
    slope_deg[dem <= 0.7] = 0.0
    return slope_deg


def _render_base(dem):
    land = dem > 0.7
    normalized = np.clip(dem / 1450, 0, 1)
    gy, gx = np.gradient(dem)
    shade = np.clip(0.96 - gx * 0.016 - gy * 0.012, 0.72, 1.12)
    pixels = np.empty((*dem.shape, 3), dtype='float32')
    pixels[:] = (127, 177, 195)
    colors = np.stack((213 - normalized * 66, 215 - normalized * 69,
                       186 - normalized * 77), axis=-1)
    pixels[land] = colors[land]
    pixels[land] *= shade[land, None]
    return Image.fromarray(np.clip(pixels, 0, 255).astype('uint8'))


def _tile_transform(left_tile, top_tile, width, height, zoom):
    metres_per_pixel = 2 * WEB_EDGE / (TILE_SIZE * (1 << zoom))
    west = -WEB_EDGE + left_tile * TILE_SIZE * metres_per_pixel
    north = WEB_EDGE - top_tile * TILE_SIZE * metres_per_pixel
    return from_bounds(west, north - height * metres_per_pixel,
                       west + width * metres_per_pixel, north, width, height)


def _style_polygon(kind):
    if kind in {'forest', 'wood'}: return (102, 145, 100)
    if kind in {'scrub', 'heath'}: return (160, 175, 119)
    if kind in {'grass', 'meadow', 'park', 'recreation_ground'}: return (153, 184, 126)
    if kind in {'farmland', 'farm', 'orchard', 'vineyard'}: return (205, 202, 154)
    if kind in {'residential', 'commercial'}: return (195, 187, 177)
    if kind in {'industrial', 'military', 'railway'}: return (175, 174, 171)
    if kind in {'beach', 'sand'}: return (231, 216, 169)
    if kind in {'cemetery', 'allotments'}: return (156, 181, 143)
    return None


_ROAD_TIERS = (
    (
        None,
        (194, 186, 164),
        (194, 186, 164),
        {10: (1, 1), 11: (1, 1), 12: (1, 3)},
    ),
    (
        ('service', 'track', 'track_grade1', 'track_grade2', 'track_grade3',
         'track_grade4', 'track_grade5'),
        (215, 205, 174),
        (164, 158, 143),
        {10: (1, 2), 11: (1, 2), 12: (2, 4)},
    ),
    (
        ('residential', 'unclassified', 'living_street'),
        (242, 238, 216),
        (158, 157, 144),
        {10: (1, 2), 11: (2, 3), 12: (3, 5)},
    ),
    (
        ('tertiary', 'tertiary_link'),
        (248, 229, 170),
        (152, 144, 116),
        {10: (1, 2), 11: (2, 4), 12: (4, 6)},
    ),
    (
        ('secondary', 'secondary_link'),
        (240, 203, 125),
        (147, 128, 95),
        {10: (2, 4), 11: (3, 5), 12: (5, 7)},
    ),
    (
        ('primary', 'primary_link'),
        (235, 177, 91),
        (139, 113, 82),
        {10: (2, 4), 11: (4, 6), 12: (6, 8)},
    ),
    (
        ('motorway', 'motorway_link', 'trunk', 'trunk_link'),
        (227, 143, 71),
        (124, 94, 69),
        {10: (3, 5), 11: (5, 7), 12: (7, 9)},
    ),
)

_ROAD_TIER_BY_FCLASS = {
    kind: index
    for index, (kinds, _, _, _) in enumerate(_ROAD_TIERS)
    if kinds is not None
    for kind in kinds
}

_STRATEGIC_ROAD_CLASSES = tuple(kind for kinds, _, _, _ in _ROAD_TIERS[-2:] for kind in kinds)

_ROAD_CLASSES_BY_DETAIL = {
    'major': tuple(
        kind
        for index in (4, 5, 6)
        for kind in _ROAD_TIERS[index][0]
    ),
    'arterial': tuple(
        kind
        for index in (3, 4, 5, 6)
        for kind in _ROAD_TIERS[index][0]
    ),
    'local': tuple(
        kind
        for index in (1, 2, 3, 4, 5, 6)
        for kind in _ROAD_TIERS[index][0]
    ),
    'all': None,
}


def validate_road_detail(road_detail):
    """Validate a requested OSM road detail mode."""
    if type(road_detail) is not str or road_detail not in ROAD_DETAIL_MODES:
        raise ValueError(f"Road detail must be one of: {', '.join(ROAD_DETAIL_MODES)}")
    return road_detail


def _resolve_road_detail(road_detail, zoom):
    if road_detail != 'auto':
        return road_detail
    if zoom <= 10:
        return 'major'
    if zoom == 11:
        return 'arterial'
    return 'local'


def _road_style_for_tier(tier, zoom):
    _, inside, border, widths = _ROAD_TIERS[tier]
    zoom_bucket = 10 if zoom <= 10 else 11 if zoom == 11 else 12
    width_px, border_width = widths[zoom_bucket]
    return width_px, inside, border, border_width


def _replace_strategic_roads(cells, geometries, bounds, dimensions):
    width, height = dimensions
    extent = box(*bounds)
    lines = []
    for geometry in geometries:
        clipped = geometry if extent.covers(geometry) else extent.intersection(geometry)
        lines.extend(part for part in _parts(clipped)
                     if part.geom_type == 'LineString' and part.length > 0)
    roads = rasterize(lines, out_shape=(height, width), transform=from_bounds(*bounds, width, height),
                      all_touched=True, dtype='uint8')
    road_cells = water_cells_skipped = 0
    for cell in cells:
        cell.pop('road', None)
        if roads[cell['row'], cell['column']]:
            if cell['terrain'] == 'StrategicWater':
                water_cells_skipped += 1
            else:
                cell['road'] = True
                road_cells += 1
    return {'classes': list(_STRATEGIC_ROAD_CLASSES), 'road_cells': road_cells,
            'water_cells_skipped': water_cells_skipped}


def _world_copy(source, src_transform, src_shape, bounds, destination_size):
    target = np.zeros((3, destination_size, destination_size), dtype='uint8')
    target_transform = from_bounds(*bounds, destination_size, destination_size)
    values = np.asarray(source)
    for index in range(3):
        reproject(values[:, :, index], target[index], src_transform=src_transform,
                  src_crs='EPSG:3857', dst_transform=target_transform,
                  dst_crs='EPSG:4326', dst_nodata=0, resampling=Resampling.bilinear)
    return np.moveaxis(target, 0, 2).copy()


def _validate_bounds(bounds_wgs84):
    if (not isinstance(bounds_wgs84, (tuple, list)) or len(bounds_wgs84) != 4
            or any(type(v) not in (int, float) or not math.isfinite(v) for v in bounds_wgs84)):
        raise ValueError('OSM rendering requires four finite WGS84 bounds')
    west, south, east, north = map(float, bounds_wgs84)
    if not -180 <= west < east <= 180 or not -85 < south < north < 85:
        raise ValueError('Invalid OSM tile rendering rectangle')
    return west, south, east, north


def _tile_grid(west, south, east, north, zoom):
    x0, y1 = _web_pixel(west, south, zoom)
    x1, y0 = _web_pixel(east, north, zoom)
    left_tile, top_tile = math.floor(x0 / TILE_SIZE), math.floor(y0 / TILE_SIZE)
    right_tile, bottom_tile = math.ceil(x1 / TILE_SIZE), math.ceil(y1 / TILE_SIZE)
    width = (right_tile - left_tile) * TILE_SIZE
    height = (bottom_tile - top_tile) * TILE_SIZE
    return left_tile, top_tile, right_tile, bottom_tile, width, height


def select_osm_zoom(bounds_wgs84, *, max_pixels=MAX_RENDER_PIXELS):
    """Choose the highest integer zoom in 8..13 that fits within the pixel limit."""
    west, south, east, north = _validate_bounds(bounds_wgs84)
    for candidate in range(MAX_ZOOM, MIN_ZOOM - 1, -1):
        _, _, _, _, width, height = _tile_grid(west, south, east, north, candidate)
        if width * height <= max_pixels:
            return candidate
    raise ValueError('Selected OSM zoom/area would create too many raster pixels')


def _geopackage_paths(geopackage):
    if isinstance(geopackage, (str, Path)):
        paths = [Path(geopackage).resolve()]
    elif isinstance(geopackage, (list, tuple)) and geopackage and all(
            isinstance(item, (str, Path)) for item in geopackage):
        paths = [Path(item).resolve() for item in geopackage]
    else:
        raise ValueError('OSM tile rendering requires one or more GeoPackage source files')
    if any(not path.is_file() for path in paths):
        raise ValueError('OSM tile rendering requires source files, zoom 8..13 and surface size 512..8192')
    return paths


def render_osm_tiles(geopackage, geotiff, bounds_wgs84, destination, *, zoom=None,
                     surface_size=4096, render_labels=False, grid_dimensions=(101, 101),
                     road_detail='auto'):
    """Render an OSM web-tile mosaic and an aligned authored map surface."""
    road_detail = validate_road_detail(road_detail)
    geopackages = _geopackage_paths(geopackage)
    geotiff, destination = Path(geotiff).resolve(), Path(destination).resolve()
    if destination.exists():
        raise FileExistsError(destination)
    if (not isinstance(grid_dimensions, (tuple, list)) or len(grid_dimensions) != 2
            or any(type(value) is not int or not 1 <= value <= 8192 for value in grid_dimensions)):
        raise ValueError('Terrain grid dimensions must be 1..8192 cells per axis')
    grid_width, grid_height = grid_dimensions
    if (not geotiff.is_file()
            or (zoom is not None and (type(zoom) is not int or not MIN_ZOOM <= zoom <= MAX_ZOOM))
            or type(surface_size) is not int or not 512 <= surface_size <= 8192):
        raise ValueError('OSM tile rendering requires source files, zoom 8..13 and surface size 512..8192')
    west, south, east, north = _validate_bounds(bounds_wgs84)
    resolved_bounds = (west, south, east, north)
    if zoom is None:
        zoom = select_osm_zoom(resolved_bounds)
    resolved_road_detail = _resolve_road_detail(road_detail, zoom)
    left_tile, top_tile, right_tile, bottom_tile, width, height = _tile_grid(
        west, south, east, north, zoom)
    if width * height > MAX_RENDER_PIXELS:
        raise ValueError('Selected OSM zoom/area would create too many raster pixels')
    transform = _tile_transform(left_tile, top_tile, width, height, zoom)
    dem = _web_dem(geotiff, transform, (height, width))
    canvas = _render_base(dem)
    forest = Image.new('L', (width, height), 0)
    urban = Image.new('L', (width, height), 0)
    draw = ImageDraw.Draw(canvas)
    forest_draw = ImageDraw.Draw(forest)
    urban_draw = ImageDraw.Draw(urban)

    def project(lon, lat):
        lon_px, lat_px = _web_pixel(lon, lat, zoom)
        return (round(lon_px - left_tile * TILE_SIZE),
                round(lat_px - top_tile * TILE_SIZE))

    databases = []
    counts = {}
    try:
        for path in geopackages:
            databases.append(sqlite3.connect(path))
        for table in ('gis_osm_landuse_a_free', 'gis_osm_natural_a_free'):
            number = 0
            for database in databases:
                for geometry, kind, _ in _rows(database, table, resolved_bounds):
                    color = _style_polygon(kind)
                    if color is None: continue
                    _draw_polygon(draw, geometry, project, color)
                    if kind in {'forest', 'wood'}:
                        _draw_polygon(forest_draw, geometry, project, 255)
                    if kind in {'residential', 'commercial', 'industrial'}:
                        _draw_polygon(urban_draw, geometry, project, 220)
                    number += 1
            counts[table] = number
        for table in ('gis_osm_water_a_free',):
            counts[table] = 0
            for database in databases:
                for geometry, _, _ in _rows(database, table, resolved_bounds):
                    _draw_polygon(draw, geometry, project, (108, 162, 190))
                    counts[table] += 1
        for database in databases:
            for geometry, _, _ in _rows(database, 'gis_osm_buildings_a_free', resolved_bounds):
                _draw_polygon(draw, geometry, project, (166, 155, 138))
                _draw_polygon(urban_draw, geometry, project, 255)
                counts['buildings'] = counts.get('buildings', 0) + 1
        for database in databases:
            for geometry, _, _ in _rows(database, 'gis_osm_waterways_free', resolved_bounds):
                _draw_line(draw, geometry, project, (105, 159, 188), 2)
                counts['waterways'] = counts.get('waterways', 0) + 1
        for database in databases:
            for geometry, _, _ in _rows(database, 'gis_osm_railways_free', resolved_bounds):
                _draw_line(draw, geometry, project, (100, 102, 101), 2)
                counts['railways'] = counts.get('railways', 0) + 1
        road_count = 0
        roads_by_tier = {}
        strategic_roads = []
        allowed_roads = _ROAD_CLASSES_BY_DETAIL[resolved_road_detail]
        for database in databases:
            for geometry, kind, _ in _rows(database, 'gis_osm_roads_free', resolved_bounds, fclasses=allowed_roads):
                if kind in _STRATEGIC_ROAD_CLASSES:
                    strategic_roads.append(geometry)
                tier = _ROAD_TIER_BY_FCLASS.get(kind, 0)
                road_count += 1
                for part in _parts(geometry):
                    if part.geom_type == 'LineString':
                        points = [project(x, y) for x, y in part.coords]
                        if len(points) >= 2:
                            roads_by_tier.setdefault(tier, []).append(points)
        for tier in sorted(roads_by_tier):
            width_px, inside, border, border_width = _road_style_for_tier(tier, zoom)
            lines = roads_by_tier[tier]
            for points in lines:
                draw.line(points, fill=border, width=border_width, joint='curve')
            for points in lines:
                draw.line(points, fill=inside, width=width_px, joint='curve')
        counts['roads'] = road_count
        counts['city_labels'] = 0
        if render_labels:
            font_path = Path('C:/Windows/Fonts/arial.ttf')
            font = ImageFont.truetype(str(font_path), 16) if font_path.is_file() else ImageFont.load_default()
            for database in databases:
                for geometry, kind, name in _rows(database, 'gis_osm_places_free', resolved_bounds):
                    if kind not in {'city', 'town'} or not name: continue
                    for point in _parts(geometry):
                        if point.geom_type == 'Point':
                            x, y = project(point.x, point.y)
                            draw.text((x + 4, y - 7), name, font=font, fill=(42, 50, 47),
                                      stroke_width=2, stroke_fill=(244, 239, 218))
                            counts['city_labels'] += 1
    finally:
        for database in databases:
            database.close()

    canvas = ImageEnhance.Contrast(canvas).enhance(1.12)
    canvas = ImageEnhance.Brightness(canvas).enhance(0.84)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.osm-tiles-', dir=destination.parent) as temporary:
        staged = Path(temporary) / 'result'
        staged.mkdir()
        tile_root = staged / 'tiles' / str(zoom)
        for column in range(left_tile, right_tile):
            path = tile_root / str(column)
            path.mkdir(parents=True, exist_ok=True)
            for row in range(top_tile, bottom_tile):
                tile = canvas.crop(((column - left_tile) * TILE_SIZE,
                                    (row - top_tile) * TILE_SIZE,
                                    (column - left_tile + 1) * TILE_SIZE,
                                    (row - top_tile + 1) * TILE_SIZE))
                tile.save(path / f'{row}.png')
        canvas.save(staged / 'tile-mosaic.png')
        image = Image.fromarray(_world_copy(canvas, transform, (height, width),
                                           resolved_bounds, surface_size))
        image.save(staged / 'surface.png')
        target_transform = from_bounds(west, south, east, north, grid_width, grid_height)
        slope_deg = _dem_slope_degrees(dem, top_tile, zoom)
        masks = {}
        for key, pixels in [('water', (dem <= 0.7).astype('float32')),
                            ('forest', np.asarray(forest).astype('float32') / 255),
                            ('urban', np.asarray(urban).astype('float32') / 255),
                            ('slope', slope_deg)]:
            cells = np.zeros((grid_height, grid_width), dtype='float32')
            reproject(pixels, cells, src_transform=transform, src_crs='EPSG:3857',
                      dst_transform=target_transform, dst_crs='EPSG:4326',
                      resampling=Resampling.average)
            masks[key] = cells
        terrain = []
        counts_by_terrain = {}
        mountain_forest_cells = 0
        for row in range(grid_height):
            for column in range(grid_width):
                if masks['water'][row, column] >= 0.60:
                    kind = 'StrategicWater'
                elif masks['urban'][row, column] >= 0.36:
                    kind = 'StrategicUrban'
                elif masks['forest'][row, column] >= 0.42:
                    kind = 'StrategicForest'
                elif masks['slope'][row, column] >= MOUNTAIN_SEMIURBAN_SLOPE_DEG:
                    kind = 'StrategicForest'
                    mountain_forest_cells += 1
                elif masks['urban'][row, column] >= 0.11:
                    kind = 'StrategicSemiUrban'
                elif masks['slope'][row, column] >= MOUNTAIN_PLAIN_SLOPE_DEG:
                    kind = 'StrategicForest'
                    mountain_forest_cells += 1
                else:
                    kind = 'StrategicPlain'
                terrain.append({'row': row, 'column': column, 'terrain': kind})
                counts_by_terrain[kind] = counts_by_terrain.get(kind, 0) + 1
        strategic_road_report = _replace_strategic_roads(terrain, strategic_roads, resolved_bounds, grid_dimensions)
        (staged / 'strategic-grid-cells.json').write_text(json.dumps(terrain) + '\n', encoding='utf-8')
        source_hashes = [_sha256(path) for path in geopackages]
        report = {'format': 'agf-osm-raster-tiles/v1',
                  'source': str(geopackages[0]), 'source_sha256': source_hashes[0],
                  'sources': [str(path) for path in geopackages],
                  'sources_sha256': source_hashes,
                  'dem': str(geotiff), 'dem_sha256': _sha256(geotiff),
                  'bounds_wgs84': [west, south, east, north], 'zoom': zoom,
                  'tile_range': [left_tile, top_tile, right_tile, bottom_tile],
                  'tile_count': (right_tile - left_tile) * (bottom_tile - top_tile),
                  'surface_size': [surface_size, surface_size],
                  'raster_origin': 'northwest',
                  'grid_dimensions': {'width': grid_width, 'height': grid_height},
                  'labels_rendered': render_labels,
                  'road_detail': {'requested': road_detail, 'resolved': resolved_road_detail},
                  'strategic_roads': strategic_road_report,
                  'source_attribution': 'Map data © OpenStreetMap contributors (ODbL)',
                  'feature_counts': counts, 'terrain_cells': counts_by_terrain,
                  'mountain_forest_cells': mountain_forest_cells,
                  'runtime_verified': False}
        (staged / 'osm-tiles.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n',
                                              encoding='utf-8')
        staged.rename(destination)
    return report
