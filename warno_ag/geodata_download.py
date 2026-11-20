"""On-demand, attributed sources for a user-selected geographic rectangle.

Copernicus DEM comes from its public COG bucket. OSM features come from a
Geofabrik regional extract; raster game tiles are rendered locally from that
extract, never bulk-fetched from OSMF's community tile servers.
"""
import hashlib
import json
import math
from pathlib import Path
import tempfile
import zipfile

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.transform import from_bounds
from rasterio.warp import reproject
from rasterio.windows import Window, from_bounds as window_from_bounds, transform as window_transform
import requests
from shapely.geometry import box, shape
from shapely.ops import unary_union


EARTH_SEARCH = 'https://earth-search.aws.element84.com/v1/search'
GEOFABRIK_INDEX = 'https://download.geofabrik.de/index-v1.json'
USER_AGENT = 'WARNO-Army-General-Editor/0.1 (desktop geodata import)'
DEFAULT_MAX_SPAN_DEGREES = 18
MAX_DEM_TILES = 256
MAX_DEM_MOSAIC_AXIS = 8192
MAX_DEM_STAC_PAGES = 10
MAX_OSM_EXTRACTS = 12
MAX_OSM_ARCHIVE_BYTES = 2_500_000_000
MAX_OSM_GPKG_BYTES = 6_000_000_000
MIN_OSM_OVERLAP = 0.005
MIN_OSM_GAIN = 0.005


def _bounds(values, *, max_span=DEFAULT_MAX_SPAN_DEGREES):
    if (not isinstance(values, (tuple, list)) or len(values) != 4
            or any(type(value) not in (int, float) or not math.isfinite(value)
                   for value in values)):
        raise ValueError('Geodata requires four finite WGS84 coordinates')
    west, south, east, north = map(float, values)
    if (not -180 <= west < east <= 180 or not -85 < south < north < 85
            or east - west > max_span or north - south > max_span):
        limit_label = 'three' if max_span == 3 else f'{max_span:g}'
        raise ValueError(f'Choose a rectangle no wider than {limit_label} degrees in either direction')
    return west, south, east, north


def _digest(path):
    checksum = hashlib.sha256()
    with Path(path).open('rb') as stream:
        while block := stream.read(1024 * 1024):
            checksum.update(block)
    return checksum.hexdigest()


def _session():
    session = requests.Session()
    session.headers.update({'User-Agent': USER_AGENT})
    return session


def _canonical_geofabrik_url(url):
    prefix = 'https://download.geofabrik.de/'
    suffix = '-latest-free.gpkg.zip'
    if not isinstance(url, str) or not url.startswith(prefix) or not url.endswith(suffix):
        return None
    parts = url[len(prefix):].split('/')
    stem = parts[-1][:-len(suffix)]
    if len(parts) >= 2 and parts[-2] == stem:
        parts.pop(-2)
    return prefix + '/'.join(parts)


def _same_download_url(cached_url, requested_url):
    if cached_url == requested_url:
        return True
    canonical_cached = _canonical_geofabrik_url(cached_url)
    canonical_requested = _canonical_geofabrik_url(requested_url)
    return canonical_cached is not None and canonical_cached == canonical_requested


def _download(session, url, target, max_bytes, *, progress=None):
    """Keep a source in a checked cache without replacing conflicting bytes."""
    target = Path(target)
    receipt = target.with_name(target.name + '.source.json')
    if target.is_file() and receipt.is_file():
        record = json.loads(receipt.read_text(encoding='utf-8'))
        if not _same_download_url(record.get('url'), url) or record.get('sha256') != _digest(target):
            raise ValueError('Cached geodata changed; inspect its receipt: ' + str(target))
        if progress: progress(1.0)
        return record
    if target.exists() or receipt.exists():
        raise ValueError('Incomplete geodata cache; inspect before retrying: ' + str(target))
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.geodata-', dir=target.parent) as temporary:
        pending = Path(temporary) / 'download'
        size = 0
        with session.get(url, stream=True, timeout=(20, 120)) as response:
            response.raise_for_status()
            announced = int(response.headers.get('Content-Length', '0'))
            if announced > max_bytes:
                raise ValueError('Geodata download exceeds the bounded import size')
            checksum = hashlib.sha256()
            with pending.open('wb') as output:
                for chunk in response.iter_content(1024 * 1024):
                    if not chunk: continue
                    size += len(chunk)
                    if size > max_bytes:
                        raise ValueError('Geodata download exceeds the bounded import size')
                    output.write(chunk); checksum.update(chunk)
                    if progress and announced:
                        progress(min(0.99, size / announced))
            record = {'url': url, 'resolved_url': response.url, 'bytes': size,
                      'sha256': checksum.hexdigest()}
        pending.rename(target)
        receipt.write_text(json.dumps(record, indent=2) + '\n', encoding='utf-8')
        if progress: progress(1.0)
        return record


def _dem_url(s3):
    prefix = 's3://copernicus-dem-30m/'
    if not isinstance(s3, str) or not s3.startswith(prefix) or not s3.endswith('.tif'):
        raise ValueError('Unexpected Copernicus DEM STAC asset')
    return 'https://copernicus-dem-30m.s3.eu-central-1.amazonaws.com/' + s3[len(prefix):]


def _stac_features(session, bounds):
    payload = {'collections': ['cop-dem-glo-30'], 'bbox': list(bounds), 'limit': MAX_DEM_TILES}
    url = EARTH_SEARCH
    method = 'POST'
    features = {}
    for _ in range(MAX_DEM_STAC_PAGES):
        if method == 'GET':
            response = session.get(url, timeout=40)
        else:
            response = session.post(url, json=payload, timeout=40)
        response.raise_for_status()
        body = response.json()
        for feature in body.get('features', []):
            features[feature['id']] = feature
            if len(features) > MAX_DEM_TILES:
                raise ValueError(f'Copernicus DEM selection requires 1..{MAX_DEM_TILES} public tiles')
        next_link = next((link for link in body.get('links', []) if link.get('rel') == 'next'), None)
        if not next_link or not next_link.get('href'):
            break
        url = next_link['href']
        method = str(next_link.get('method', 'GET')).upper()
        if method == 'POST':
            next_body = next_link.get('body', {})
            payload = {**payload, **next_body} if next_link.get('merge', False) else next_body
    if not 1 <= len(features) <= MAX_DEM_TILES:
        raise ValueError(f'Copernicus DEM selection requires 1..{MAX_DEM_TILES} public tiles')
    return sorted(features.values(), key=lambda item: item['id'])


def _mosaic_dem_tiles(rows, bounds, *, progress=None):
    expected_crs = rasterio.crs.CRS.from_epsg(4326)
    source_bounds = [math.inf, math.inf, -math.inf, -math.inf]
    with rasterio.Env(GDAL_NUM_THREADS='ALL_CPUS'):
        for row in rows:
            with rasterio.open(row['path']) as src:
                if src.crs != expected_crs:
                    raise ValueError('Copernicus DEM tile CRS changed unexpectedly')
                source_bounds[0] = min(source_bounds[0], float(src.bounds.left))
                source_bounds[1] = min(source_bounds[1], float(src.bounds.bottom))
                source_bounds[2] = max(source_bounds[2], float(src.bounds.right))
                source_bounds[3] = max(source_bounds[3], float(src.bounds.top))
        west, south, east, north = bounds
        padding_x = (east - west) * 0.11
        padding_y = (north - south) * 0.11
        padded = [min(west, max(source_bounds[0], west - padding_x)),
                  min(south, max(source_bounds[1], south - padding_y)),
                  max(east, min(source_bounds[2], east + padding_x)),
                  max(north, min(source_bounds[3], north + padding_y))]
        width = min(MAX_DEM_MOSAIC_AXIS, max(512, math.ceil((padded[2] - padded[0]) * 3600)))
        height = min(MAX_DEM_MOSAIC_AXIS, max(512, math.ceil((padded[3] - padded[1]) * 3600)))
        transform = from_bounds(*padded, width, height)
        elevation = np.full((height, width), np.nan, dtype='float32')
        for index, row in enumerate(rows):
            with rasterio.open(row['path']) as src:
                overlap = (max(padded[0], float(src.bounds.left)),
                           max(padded[1], float(src.bounds.bottom)),
                           min(padded[2], float(src.bounds.right)),
                           min(padded[3], float(src.bounds.top)))
                if overlap[0] >= overlap[2] or overlap[1] >= overlap[3]:
                    continue
                window = window_from_bounds(*overlap, transform=transform)
                col0 = max(0, math.floor(window.col_off) - 1)
                row0 = max(0, math.floor(window.row_off) - 1)
                col1 = min(width, math.ceil(window.col_off + window.width) + 1)
                row1 = min(height, math.ceil(window.row_off + window.height) + 1)
                if col1 <= col0 or row1 <= row0:
                    continue
                clipped = Window(col0, row0, col1 - col0, row1 - row0)
                tile_buffer = np.full((clipped.height, clipped.width), np.nan, dtype='float32')
                reproject(rasterio.band(src, 1), tile_buffer,
                          src_transform=src.transform, src_crs=src.crs,
                          src_nodata=src.nodata,
                          dst_transform=window_transform(clipped, transform),
                          dst_crs='EPSG:4326', dst_nodata=np.nan,
                          resampling=Resampling.bilinear)
                valid = np.isfinite(tile_buffer)
                elevation[row0:row1, col0:col1][valid] = tile_buffer[valid]
            if progress:
                progress(round(65 + (index + 1) / len(rows) * 30), 'Mosaicking Copernicus DEM tiles')
    np.nan_to_num(elevation, copy=False, nan=0, posinf=0, neginf=0)
    np.maximum(elevation, 0, out=elevation)
    if not np.any(elevation > 0.75):
        raise ValueError('Copernicus DEM contains no land in the selected area')
    return elevation, transform, padded


def download_copernicus_dem(bounds_wgs84, destination, cache, *, progress=None):
    """Fetch public COG tiles intersecting the rectangle and emit one GeoTIFF."""
    bounds = _bounds(bounds_wgs84)
    destination = Path(destination).resolve()
    cache = Path(cache).resolve()
    if destination.exists():
        raise FileExistsError(destination)
    with _session() as session:
        features = _stac_features(session, bounds)
        rows = []
        for index, feature in enumerate(features):
            url = _dem_url(feature['assets']['data']['href'])
            path = cache / 'copernicus-glo30' / (feature['id'] + '.tif')
            record = _download(session, url, path, 300_000_000,
                               progress=(lambda fraction, i=index: progress(
                                   round((i + fraction) / len(features) * 65),
                                   'Downloading Copernicus DEM tiles') if progress else None))
            rows.append({'id': feature['id'], 'path': str(path), **record})
            if progress: progress(round((index + 1) / len(features) * 65), 'Downloading Copernicus DEM tiles')
    elevation, transform, padded = _mosaic_dem_tiles(rows, bounds, progress=progress)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.copdem-', dir=destination.parent) as temporary:
        staged = Path(temporary) / 'result'
        staged.mkdir()
        mosaic = staged / 'dem-source.tif'
        with rasterio.open(mosaic, 'w', driver='GTiff', width=elevation.shape[1],
                           height=elevation.shape[0], count=1, dtype='float32', crs='EPSG:4326',
                           transform=transform, nodata=0, compress='deflate', tiled=True,
                           blockxsize=256, blockysize=256) as output:
            output.write(elevation, 1)
        report = {'format': 'agf-copernicus-dem-download/v1',
                  'requested_bounds_wgs84': list(bounds), 'mosaic_bounds_wgs84': padded,
                  'mosaic_size': [elevation.shape[1], elevation.shape[0]],
                  'mosaic_sha256': _digest(mosaic), 'source_tiles': rows,
                  'attribution': 'Contains modified Copernicus DEM data (2021)',
                  'license_url': 'https://dataspace.copernicus.eu/explore-data/data-collections/copernicus-contributing-missions/collections-description/COP-DEM',
                  'runtime_verified': False}
        (staged / 'dem-source.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n',
                                                encoding='utf-8')
        staged.rename(destination)
    if progress: progress(100, 'Copernicus DEM mosaic ready')
    return report


def _geofabrik_regions(index, bounds):
    selection = box(*bounds)
    candidates = []
    for item in index.get('features', []):
        properties = item.get('properties', {})
        identifier = properties.get('id')
        urls = properties.get('urls', {})
        gpkg = urls.get('gpkg')
        shp = urls.get('shp')
        if not isinstance(identifier, str) or not identifier:
            continue
        if isinstance(gpkg, str) and gpkg.endswith('-latest-free.gpkg.zip'):
            gpkg_url = gpkg
        elif isinstance(shp, str) and shp.endswith('-latest-free.shp.zip'):
            gpkg_url = shp.replace('-latest-free.shp.zip', '-latest-free.gpkg.zip')
        else:
            continue
        geometry = shape(item['geometry'])
        if not geometry.is_valid:
            geometry = geometry.buffer(0)
        if geometry.area <= 0:
            continue
        clipped = geometry.intersection(selection)
        overlap = clipped.area / selection.area
        if overlap >= MIN_OSM_OVERLAP:
            candidates.append({
                'id': identifier,
                'url': gpkg_url,
                'full_area': geometry.area,
                'clipped': clipped,
                'overlap': overlap,
            })
    if not candidates:
        raise ValueError('No bounded Geofabrik OSM extract covers the selected land')
    compact_candidates = []
    for candidate in candidates:
        smaller = [
            other for other in candidates
            if other['id'] != candidate['id']
            and other['full_area'] < candidate['full_area']
            and other['clipped'].intersection(candidate['clipped']).area >= other['clipped'].area * 0.90
        ]
        if smaller:
            covered = candidate['clipped'].intersection(
                unary_union([other['clipped'] for other in smaller])).area
            if covered >= candidate['clipped'].area * 0.85:
                continue
        compact_candidates.append(candidate)
    if compact_candidates:
        candidates = compact_candidates
    remaining = unary_union([candidate['clipped'] for candidate in candidates])
    selected = []
    chosen_ids = set()
    while remaining.area / selection.area >= MIN_OSM_GAIN:
        scored = []
        for candidate in candidates:
            if candidate['id'] in chosen_ids:
                continue
            gain = candidate['clipped'].intersection(remaining).area
            if gain / selection.area >= MIN_OSM_GAIN:
                density = gain / candidate['full_area']
                scored.append((-density, -gain, candidate['full_area'], candidate['id'], candidate))
        if not scored:
            break
        scored.sort(key=lambda row: row[:4])
        chosen = scored[0][4]
        selected.append(chosen)
        chosen_ids.add(chosen['id'])
        if len(selected) > MAX_OSM_EXTRACTS:
            raise ValueError(f'Selected area requires more than {MAX_OSM_EXTRACTS} regional OSM extracts')
        remaining = remaining.difference(chosen['clipped'])
    if not selected:
        raise ValueError('No bounded Geofabrik OSM extract covers the selected land')
    pruned = list(selected)
    for candidate in sorted(selected, key=lambda item: (-item['full_area'], item['id'])):
        others = [item for item in pruned if item['id'] != candidate['id']]
        if not others:
            continue
        covered = candidate['clipped'].intersection(unary_union([item['clipped'] for item in others])).area
        if covered >= candidate['clipped'].area * 0.99:
            pruned = others
    pruned.sort(key=lambda item: (-item['overlap'], item['full_area'], item['id']))
    return [(item['id'], item['url']) for item in pruned]


def _geofabrik_region(index, bounds):
    return _geofabrik_regions(index, bounds)[0]


def _extract_geopackage_from_zip(zip_path, target_path):
    with zipfile.ZipFile(zip_path) as zipped:
        contents = [item for item in zipped.infolist() if item.filename.endswith('.gpkg')]
        if len(contents) != 1 or contents[0].file_size > MAX_OSM_GPKG_BYTES:
            raise ValueError('Regional OSM GeoPackage archive inventory changed')
        written = 0
        with zipped.open(contents[0]) as source, target_path.open('wb') as output:
            while chunk := source.read(1024 * 1024):
                written += len(chunk)
                if written > MAX_OSM_GPKG_BYTES:
                    raise ValueError('Regional OSM GeoPackage archive inventory changed')
                output.write(chunk)


def download_osm_geopackage(bounds_wgs84, destination, cache, *, progress=None):
    """Fetch licensed regional OSM extract(s) for locally rendered raster tiles."""
    bounds = _bounds(bounds_wgs84)
    destination = Path(destination).resolve()
    cache = Path(cache).resolve()
    if destination.exists():
        raise FileExistsError(destination)
    with _session() as session:
        index_response = session.get(GEOFABRIK_INDEX, timeout=40)
        index_response.raise_for_status()
        regions = _geofabrik_regions(index_response.json(), bounds)
        if progress: progress(10, 'Choosing regional OpenStreetMap extract')
        downloaded = []
        for index, (identifier, url) in enumerate(regions):
            zip_path = cache / 'geofabrik' / (identifier.replace('/', '_') + '-latest-free.gpkg.zip')
            archive = _download(
                session, url, zip_path, MAX_OSM_ARCHIVE_BYTES,
                progress=(lambda fraction, i=index: progress(
                    round(10 + (i + fraction) / len(regions) * 60),
                    'Downloading OpenStreetMap regional extract') if progress else None))
            downloaded.append((identifier, url, zip_path, archive))
            if progress:
                progress(round(10 + (index + 1) / len(regions) * 60),
                         'Downloading OpenStreetMap regional extract')
    if progress: progress(75, 'Extracting OpenStreetMap geometry')
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.osm-extract-', dir=destination.parent) as temporary:
        staged = Path(temporary) / 'result'
        staged.mkdir()
        extracts = []
        single_extract = len(downloaded) == 1
        for identifier, url, zip_path, archive in downloaded:
            filename = 'source.gpkg' if single_extract else identifier.replace('/', '_') + '.gpkg'
            target = staged / filename
            _extract_geopackage_from_zip(zip_path, target)
            extracts.append({
                'region_id': identifier,
                'file': filename,
                'source_url': url,
                'archive': archive,
                'geopackage_sha256': _digest(target),
            })
        primary = extracts[0]
        report = {'format': 'agf-osm-extract-download/v1', 'requested_bounds_wgs84': list(bounds),
                  'region_id': primary['region_id'], 'archive': primary['archive'],
                  'geopackage_sha256': primary['geopackage_sha256'],
                  'source_url': primary['source_url'],
                  'extracts': extracts,
                  'attribution': 'Map data © OpenStreetMap contributors (ODbL)',
                  'tile_server_bulk_downloaded': False, 'runtime_verified': False}
        (staged / 'osm-source.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n',
                                                encoding='utf-8')
        staged.rename(destination)
    if progress: progress(100, 'OpenStreetMap source extract ready')
    return report
