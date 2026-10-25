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

from rasterio.warp import transform

from .geodata_download import _bounds, download_copernicus_dem, download_osm_geopackage
from .geotiff import crop_geotiff, inspect_geotiff
from .osm_tiles import EARTH_RADIUS, render_osm_tiles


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
                    max(lon_a, lon_b), max(lat_a, lat_b)))


def fit_grid_to_bounds(bounds_wgs84, cell_size_m=1500):
    """Trim east/south to whole cells in a local equidistant cylindrical projection.

    This projection is linear in longitude/latitude, keeping all generated
    rasters and cells aligned. Its horizontal reference is the requested
    rectangle's centre latitude; ground distances vary with projection scale.
    """
    west, south, east, north = _bounds(bounds_wgs84)
    if (type(cell_size_m) not in (int, float) or not math.isfinite(cell_size_m)
            or cell_size_m <= 0):
        raise ValueError('Grid cell size must be a finite positive number of metres')
    reference_latitude = (south + north) / 2
    # An explicit sphere keeps this transform linear in latitude as well as
    # longitude, including on PROJ versions with ellipsoidal EQC support.
    crs = (f'+proj=eqc +lat_ts={reference_latitude} +lat_0={north} '
           f'+lon_0={west} +R={EARTH_RADIUS} +units=m +no_defs')
    xs, ys = transform('EPSG:4326', crs, [west, east], [north, south])
    width_m, height_m = xs[1] - xs[0], ys[0] - ys[1]
    # Allow a micrometre of transform round-off at an exact cell boundary.
    columns = math.floor((width_m + 1e-6) / cell_size_m)
    rows = math.floor((height_m + 1e-6) / cell_size_m)
    if columns < 1 or rows < 1:
        raise ValueError(f'Rectangle must fit at least one {cell_size_m:g} m cell on each axis')
    if columns > 8192 or rows > 8192:
        raise ValueError('Terrain grid dimensions must be 1..8192 cells per axis')
    fitted_width, fitted_height = columns * cell_size_m, rows * cell_size_m
    lons, lats = transform(crs, 'EPSG:4326', [xs[0] + fitted_width], [ys[0] - fitted_height])
    bounds = _bounds((west, lats[0], lons[0], north))
    return {
        'dimensions': {'width': columns, 'height': rows},
        'cell_size_m': cell_size_m,
        'extent_m': {'width': fitted_width, 'height': fitted_height},
        'requested_extent_m': {'width': width_m, 'height': height_m},
        'trimmed_m': {'east': max(0, width_m - fitted_width),
                      'south': max(0, height_m - fitted_height)},
        'requested_bounds_wgs84': [west, south, east, north],
        'bounds_wgs84': list(bounds),
        'measurement_crs': crs,
        'reference_latitude': reference_latitude,
        'anchor': 'northwest',
    }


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
                          surface_size=4096, elevation_ceiling_m=1600, zoom=12,
                          progress=None, cell_size_m=None):
    bounds = _bounds(bounds_wgs84)
    grid = fit_grid_to_bounds(bounds, cell_size_m) if cell_size_m is not None else None
    if grid is not None:
        bounds = tuple(grid['bounds_wgs84'])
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
        grid_options = ({'grid_dimensions': (grid['dimensions']['width'], grid['dimensions']['height'])}
                        if grid is not None else {})
        rendered = render_osm_tiles(osm_dir / 'source.gpkg', dem_dir / 'dem-source.tif',
                                    bounds, stage / 'surface', zoom=zoom,
                                    surface_size=surface_size, render_labels=False, **grid_options)
        rendered = rewrite_report(stage / 'surface' / 'osm-tiles.json',
                                  {'source': '../osm/source.gpkg',
                                   'dem': '../dem/dem-source.tif'})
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
        if grid is not None:
            report['strategic_grid'] = grid
        (stage / 'geodata.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n',
                                           encoding='utf-8')
        stage.rename(destination)
    update(100, 'Geographic map ready')
    return report


def cli_progress(percent, stage):
    print(f'AGF_EDITOR_PROGRESS\t{percent}\t{stage}', file=sys.stderr, flush=True)
