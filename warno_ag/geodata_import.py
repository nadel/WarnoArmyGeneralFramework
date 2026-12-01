"""One bounded, on-demand geographic import for a user-picked campaign map.

Raw public sources stay in a checked cache. The project receives only locally
rendered assets and a provenance report; OSMF tile servers are never scraped.
"""
import json
import math
from pathlib import Path
import re
import sys
import tempfile

from .geodata_download import (DEFAULT_MAX_SPAN_DEGREES, _bounds,
                               download_copernicus_dem, download_osm_geopackage)
from .geotiff import crop_geotiff, inspect_geotiff
from .osm_tiles import EARTH_RADIUS, MAX_ZOOM, MIN_ZOOM, render_osm_tiles, validate_road_detail
from .strategic_map_contract import MAX_MAP_SCALE, MIN_MAP_SCALE, validate_map_scale


GRID_DIMENSIONS = (101, 101)
GRID_CELL_SIZE_M = 1500


_CORNER = re.compile(
    r"\s*([NS])\s*([0-9]{1,2})\s*°\s*([0-9]{1,2}(?:\.[0-9]+)?)\s*['′‘’]\s*,\s*"
    r"([EW])\s*([0-9]{1,3})\s*°\s*([0-9]{1,2}(?:\.[0-9]+)?)\s*['′‘’]\s*",
    re.IGNORECASE)


def _parse_corner(value):
    match = _CORNER.fullmatch(value)
    if not match:
        raise ValueError("Expected a latitude/longitude pair in degrees and decimal minutes, "
                         "for example: N 43°42.257’, E 039°07.450’")
    lat_hemisphere, lat_degrees, lat_minutes, lon_hemisphere, lon_degrees, lon_minutes = match.groups()
    latitude_degrees, longitude_degrees = int(lat_degrees), int(lon_degrees)
    latitude_minutes, longitude_minutes = float(lat_minutes), float(lon_minutes)
    if not (0 <= latitude_minutes < 60 and 0 <= longitude_minutes < 60):
        raise ValueError('Coordinate minutes must be at least 0 and less than 60')
    latitude = latitude_degrees + latitude_minutes / 60
    longitude = longitude_degrees + longitude_minutes / 60
    if latitude > 90 or longitude > 180:
        raise ValueError('Coordinate latitude must be within 90° and longitude within 180°')
    if lat_hemisphere.upper() == 'S':
        latitude = -latitude
    if lon_hemisphere.upper() == 'W':
        longitude = -longitude
    return latitude, longitude


def bounds_from_corners(first, second):
    """Convert two opposite DDM corners to validated west/south/east/north bounds."""
    lat_a, lon_a = _parse_corner(first)
    lat_b, lon_b = _parse_corner(second)
    return _bounds((min(lon_a, lon_b), min(lat_a, lat_b),
                    max(lon_a, lon_b), max(lat_a, lat_b)), max_span=3)


def bounds_from_nw_corner(corner, scale=1):
    """Extend a DDM northwest corner by 101 scaled cells east and south.

    Use a spherical equidistant cylindrical measurement, with the completed
    rectangle's centre as its reference latitude. Ground distances vary slightly
    across the rectangle, keeping the grid aligned with latitude/longitude.
    """
    scale = validate_map_scale(scale)
    north, west = _parse_corner(corner)
    cell_size_m = GRID_CELL_SIZE_M * scale
    extent_m = GRID_DIMENSIONS[0] * cell_size_m
    south = north - math.degrees(extent_m / EARTH_RADIUS)
    reference_latitude = math.radians((north + south) / 2)
    east = west + math.degrees(extent_m / (EARTH_RADIUS * math.cos(reference_latitude)))
    return _bounds((west, south, east, north), max_span=3 * scale)


def _grid_coordinates(bounds, dimensions):
    west, south, east, north = bounds
    width, height = dimensions['width'], dimensions['height']
    cell_width, cell_height = (east - west) / width, (north - south) / height
    return {
        'format': 'agf-grid-coordinates/v1',
        'crs': 'EPSG:4326',
        'bounds_wgs84': list(bounds),
        'dimensions': dimensions,
        'raster_origin': 'northwest',
        'index_base': 0,
        'cells': [[{'latitude': north - (row + 0.5) * cell_height,
                    'longitude': west + (column + 0.5) * cell_width}
                   for column in range(width)] for row in range(height)],
    }


def import_geographic_map(bounds_wgs84, destination, cache, *, resolution=2048,
                          surface_size=4096, elevation_ceiling_m=1600, zoom=None,
                          scale=None, road_detail='auto', progress=None):
    if scale is not None:
        scale = validate_map_scale(scale)
    road_detail = validate_road_detail(road_detail)
    if zoom is not None and (type(zoom) is not int or not MIN_ZOOM <= zoom <= MAX_ZOOM):
        raise ValueError(f'OSM zoom must be an integer from {MIN_ZOOM} to {MAX_ZOOM}')
    bounds = _bounds(bounds_wgs84, max_span=3 * scale if scale is not None else DEFAULT_MAX_SPAN_DEGREES)
    destination = Path(destination).resolve()
    cache = Path(cache).resolve()
    if destination.exists():
        raise FileExistsError(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    last_progress = None

    def update(percent, stage):
        nonlocal last_progress
        if progress:
            current = (max(0, min(100, round(percent))), stage)
            if current != last_progress:
                progress(*current)
                last_progress = current

    def rewrite_report(path, source_fields):
        report = json.loads(path.read_text(encoding='utf-8'))
        report.update(source_fields)
        path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        return report

    with tempfile.TemporaryDirectory(prefix='.geodata-import-', dir=destination.parent) as temp:
        stage = Path(temp) / 'result'
        stage.mkdir()
        dem_dir = stage / 'dem'
        osm_dir = stage / 'osm'
        update(1, 'Locating Copernicus elevation sources')
        dem = download_copernicus_dem(bounds, dem_dir, cache,
                                      progress=lambda p, s: update(2 + p * 0.35, s))
        update(40, 'Locating OpenStreetMap extract')
        osm = download_osm_geopackage(bounds, osm_dir, cache,
                                      progress=lambda p, s: update(40 + p * 0.30, s))
        update(72, 'Cropping and orienting heightmap')
        cropped = crop_geotiff(dem_dir / 'dem-source.tif', bounds, resolution,
                               stage / 'heightmap', elevation_ceiling_m=elevation_ceiling_m)
        inspect_geotiff(dem_dir / 'dem-source.tif', stage / 'dem-preview')
        cropped = rewrite_report(stage / 'heightmap' / 'crop.json',
                                 {'source': '../dem/dem-source.tif'})
        rewrite_report(stage / 'dem-preview' / 'geotiff.json',
                       {'source': '../dem/dem-source.tif'})
        update(78, 'Rendering OpenStreetMap tiles, map surface and cells')
        extracts = osm.get('extracts')
        osm_files = ([osm_dir / entry['file'] for entry in extracts]
                     if extracts else [osm_dir / 'source.gpkg'])
        osm_input = osm_files[0] if len(osm_files) == 1 else osm_files
        rendered = render_osm_tiles(osm_input, dem_dir / 'dem-source.tif',
                                    bounds, stage / 'surface', zoom=zoom,
                                    surface_size=surface_size, render_labels=False,
                                    grid_dimensions=GRID_DIMENSIONS,
                                    road_detail=road_detail)
        relative_osm = ['../osm/' + path.name for path in osm_files]
        render_fields = {'source': relative_osm[0], 'dem': '../dem/dem-source.tif'}
        if len(relative_osm) > 1 or 'sources' in rendered:
            render_fields['sources'] = relative_osm
        rendered = rewrite_report(stage / 'surface' / 'osm-tiles.json', render_fields)
        if cropped.get('raster_origin') != 'northwest' or rendered.get('raster_origin') != 'northwest':
            raise ValueError('Geographic import requires aligned north-up height and surface rasters')
        coordinates = _grid_coordinates(bounds, rendered['grid_dimensions'])
        (stage / 'grid_coordinates.json').write_text(
            json.dumps(coordinates, indent=2, allow_nan=False) + '\n', encoding='utf-8')
        report = {
            'format': 'agf-geographic-map-import/v1',
            'raster_origin': 'northwest',
            'bounds_wgs84': list(bounds), 'heightmap': 'heightmap/heightmap.png',
            'preview': 'dem-preview/preview.png',
            'surface': 'surface/surface.png',
            'strategic_grid_cells': 'surface/strategic-grid-cells.json',
            'grid_coordinates': 'grid_coordinates.json',
            'dem_source_sha256': cropped['source_sha256'],
            'dem': dem, 'osm': osm, 'render': rendered,
            'attribution': ['Contains modified Copernicus DEM data (2021)',
                            'Map data © OpenStreetMap contributors (ODbL)'],
            'tile_server_bulk_downloaded': False, 'runtime_verified': False,
        }
        if scale is not None:
            report['scale'] = scale
            report['cell_size_m'] = GRID_CELL_SIZE_M * scale
        (stage / 'geodata.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n',
                                           encoding='utf-8')
        stage.rename(destination)
    update(100, 'Geographic map ready')
    return report


def cli_progress(percent, stage):
    print(f'AGF_EDITOR_PROGRESS\t{percent}\t{stage}', file=sys.stderr, flush=True)
