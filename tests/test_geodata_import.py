"""Bounded on-demand geographic import and checked source cache."""
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import numpy as np
import rasterio
from rasterio.transform import from_bounds
from shapely.geometry import box, mapping

from warno_ag.geodata_download import (_bounds, _download, _geofabrik_region, _geofabrik_regions,
                                       download_copernicus_dem, download_osm_geopackage)
from warno_ag.geodata_import import bounds_from_nw_corner, import_geographic_map


class _Response:
    status_code = 200
    url = 'https://example.org/extract.gpkg.zip'
    headers = {'Content-Length': '6'}

    def __enter__(self): return self
    def __exit__(self, *_): pass
    def raise_for_status(self): pass
    def iter_content(self, _): yield b'OSMDEM'


class _Session:
    def __init__(self): self.calls = 0
    def get(self, *_args, **_kwargs):
        self.calls += 1
        return _Response()


class GeodataImportTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def test_bounds_reject_large_or_misordered_requests(self):
        self.assertEqual(_bounds([32, 44, 34, 45]), (32, 44, 34, 45))
        self.assertEqual(_bounds([32, 44, 41, 50]), (32, 44, 41, 50))
        for value in ([34, 44, 32, 45], [32, 44, 51, 45], [32, 44, 34, 63],
                      [32, 44, 34, float('nan')]):
            with self.subTest(value=value), self.assertRaises(ValueError):
                _bounds(value)
        with self.assertRaisesRegex(ValueError, 'three degrees'):
            _bounds([32, 44, 36, 45], max_span=3)

    def test_compact_extract_wins_when_coverage_is_nearly_equal(self):
        features = []
        for identifier, polygon in [('country', box(30, 40, 40, 50)),
                                    ('regional', box(32.4, 44.2, 34.2, 45.6))]:
            features.append({'geometry': mapping(polygon), 'properties': {
                'id': identifier, 'urls': {'shp':
                    f'https://example.org/{identifier}-latest-free.shp.zip'}}})
        region, url = _geofabrik_region({'features': features},
                                       (32.45, 44.28, 34.15, 45.55))
        self.assertEqual(region, 'regional')
        self.assertTrue(url.endswith('regional-latest-free.gpkg.zip'))
        self.assertEqual(_geofabrik_regions({'features': features},
                                            (32.45, 44.28, 34.15, 45.55)), [(region, url)])

    def test_multi_extract_selection_prefers_compact_cover_and_prunes_redundant(self):
        features = []
        polygons = [
            ('asia', box(25, 20, 60, 50)),
            ('asia/syria', box(35.7, 32.3, 42.3, 37.3)),
            ('asia/lebanon', box(35.1, 33.0, 36.6, 34.7)),
            ('asia/jordan', box(34.9, 29.1, 39.3, 33.4)),
            ('asia/israel-and-palestine', box(34.2, 29.5, 35.9, 33.3)),
            ('europe/turkey', box(26.0, 35.8, 44.8, 42.1)),
            ('asia/iraq', box(38.8, 29.1, 48.6, 37.4)),
        ]
        for identifier, polygon in polygons:
            features.append({'geometry': mapping(polygon), 'properties': {
                'id': identifier, 'urls': {'shp':
                    f'https://example.org/{identifier}-latest-free.shp.zip'}}})
        syria_4x = (34.73823333, 30.83900938, 41.27105398, 36.2828)
        selected = _geofabrik_regions({'features': features}, syria_4x)
        selected_ids = [region for region, _ in selected]
        self.assertEqual(selected_ids[0], 'asia/syria')
        self.assertEqual(set(selected_ids), {
            'asia/syria', 'asia/lebanon', 'asia/jordan',
            'asia/israel-and-palestine', 'europe/turkey', 'asia/iraq'})
        self.assertNotIn('asia', selected_ids)

        redundant_features = [
            {'geometry': mapping(box(0, 0, 10, 10)), 'properties': {
                'id': 'parent', 'urls': {'shp': 'https://example.org/parent-latest-free.shp.zip'}}},
            {'geometry': mapping(box(0, 0, 4, 10)), 'properties': {
                'id': 'partial_child', 'urls': {'shp': 'https://example.org/partial-latest-free.shp.zip'}}},
        ]
        self.assertEqual([r for r, _ in _geofabrik_regions({'features': redundant_features}, (0, 0, 10, 10))],
                         ['parent'])

    def test_download_osm_geopackage_handles_multiple_extracts_and_cache(self):
        index_payload = {'features': [
            {'geometry': mapping(box(35, 32, 38, 35)), 'properties': {
                'id': 'region/west', 'urls': {'shp': 'https://example.org/west-latest-free.shp.zip'}}},
            {'geometry': mapping(box(38, 32, 41, 35)), 'properties': {
                'id': 'region/east', 'urls': {'shp': 'https://example.org/east-latest-free.shp.zip'}}},
        ]}
        archives = {}
        for name, content in (('west', b'WEST_GPKG_DATA'), ('east', b'EAST_GPKG_DATA')):
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, 'w') as zf:
                zf.writestr(f'{name}.gpkg', content)
            archives[f'https://example.org/{name}-latest-free.gpkg.zip'] = buf.getvalue()

        class FakeResponse:
            def __init__(self, url, payload):
                self.url = url
                self._payload = payload
                self.headers = {'Content-Length': str(len(payload))} if isinstance(payload, bytes) else {}
            def __enter__(self): return self
            def __exit__(self, *_): pass
            def raise_for_status(self): pass
            def json(self): return self._payload
            def iter_content(self, _): yield self._payload

        class FakeSession:
            def __init__(self): self.downloads = []
            def __enter__(self): return self
            def __exit__(self, *_): pass
            def get(self, url, **_kwargs):
                if url.endswith('index-v1.json'):
                    return FakeResponse(url, index_payload)
                self.downloads.append(url)
                return FakeResponse(url, archives[url])

        session = FakeSession()
        cache = self.root / 'cache'
        with patch('warno_ag.geodata_download._session', return_value=session):
            first = download_osm_geopackage((35, 32, 41, 35), self.root / 'osm1', cache)
            second = download_osm_geopackage((35, 32, 41, 35), self.root / 'osm2', cache)
        self.assertEqual(len(session.downloads), 2)
        self.assertEqual(len(first['extracts']), 2)
        self.assertEqual(first['region_id'], first['extracts'][0]['region_id'])
        self.assertEqual(first['geopackage_sha256'], first['extracts'][0]['geopackage_sha256'])
        self.assertEqual([e['file'] for e in first['extracts']], [e['file'] for e in second['extracts']])
        for entry in first['extracts']:
            self.assertTrue((self.root / 'osm1' / entry['file']).is_file())
        self.assertIn('OpenStreetMap', first['attribution'])

    def test_download_copernicus_dem_paginates_and_mosaics_multiple_tiles(self):
        tiles = {}
        for col, lon in enumerate((35, 36, 37)):
            for row, lat in enumerate((32, 33)):
                tile_id = f'Copernicus_DSM_COG_10_N{lat}_00_E0{lon}_00_DEM'
                tile_path = self.root / f'{tile_id}.tif'
                elevation = np.full((32, 32), float(100 + col * 50 + row * 25), dtype='float32')
                with rasterio.open(tile_path, 'w', driver='GTiff', width=32, height=32,
                                   count=1, dtype='float32', crs='EPSG:4326',
                                   transform=from_bounds(lon, lat, lon + 1, lat + 1, 32, 32)) as dst:
                    dst.write(elevation, 1)
                tiles[tile_id] = tile_path.read_bytes()

        tile_ids = sorted(tiles)
        page1 = {
            'features': [{'id': tid, 'assets': {'data': {'href': f's3://copernicus-dem-30m/{tid}.tif'}}}
                         for tid in tile_ids[:3]],
            'links': [{'rel': 'next', 'href': 'https://example.org/stac-page-2', 'method': 'GET'}],
        }
        page2 = {
            'features': [{'id': tid, 'assets': {'data': {'href': f's3://copernicus-dem-30m/{tid}.tif'}}}
                         for tid in tile_ids[3:]],
            'links': [],
        }

        class FakeResponse:
            def __init__(self, url, payload):
                self.url = url
                self._payload = payload
                self.headers = {'Content-Length': str(len(payload))} if isinstance(payload, bytes) else {}
            def __enter__(self): return self
            def __exit__(self, *_): pass
            def raise_for_status(self): pass
            def json(self): return self._payload
            def iter_content(self, _): yield self._payload

        class FakeSession:
            def __enter__(self): return self
            def __exit__(self, *_): pass
            def post(self, url, **_kwargs):
                return FakeResponse(url, page1)
            def get(self, url, **_kwargs):
                if url == 'https://example.org/stac-page-2':
                    return FakeResponse(url, page2)
                tid = Path(url).stem
                return FakeResponse(url, tiles[tid])

        with patch('warno_ag.geodata_download._session', return_value=FakeSession()):
            report = download_copernicus_dem((34.5, 32.1, 37.9, 33.9), self.root / 'dem', self.root / 'cache')
        self.assertEqual(len(report['source_tiles']), 6)
        self.assertLessEqual(report['mosaic_size'][0], 8192)
        self.assertLessEqual(report['mosaic_size'][1], 8192)
        self.assertLessEqual(report['mosaic_bounds_wgs84'][0], 34.5)
        self.assertGreaterEqual(report['mosaic_bounds_wgs84'][2], 37.9)
        with rasterio.open(self.root / 'dem/dem-source.tif') as mosaic:
            data = mosaic.read(1)
            self.assertGreater(float(data.max()), 150.0)
            self.assertEqual(float(data[:, 0].max()), 0.0)

    def test_import_geographic_map_rejects_invalid_scale_before_downloads(self):
        for bad_scale in (0, 7, -1, 1.5, True, False, '4'):
            with self.subTest(scale=bad_scale), \
                 patch('warno_ag.geodata_import.download_copernicus_dem') as dem_dl, \
                 patch('warno_ag.geodata_import.download_osm_geopackage') as osm_dl, \
                 self.assertRaises(ValueError):
                import_geographic_map((32, 44, 34, 45), self.root / 'out', self.root / 'cache',
                                      scale=bad_scale)
            dem_dl.assert_not_called()
            osm_dl.assert_not_called()

    def test_import_geographic_map_rejects_invalid_road_detail_before_downloads(self):
        for bad_detail in ('', 'minor', 'local', None, 1, True):
            with self.subTest(road_detail=bad_detail), \
                 patch('warno_ag.geodata_import.download_copernicus_dem') as dem_dl, \
                 patch('warno_ag.geodata_import.download_osm_geopackage') as osm_dl, \
                 self.assertRaises(ValueError):
                import_geographic_map((32, 44, 34, 45), self.root / 'out', self.root / 'cache',
                                      road_detail=bad_detail)
            dem_dl.assert_not_called()
            osm_dl.assert_not_called()

    def test_import_geographic_map_records_scale_and_passes_multi_extracts(self):
        bounds = bounds_from_nw_corner("N 36°16.968', E 34°44.294'", scale=4)
        seen_osm_input = []

        def fake_dem(req_bounds, destination, _cache, **_):
            destination.mkdir()
            (destination / 'dem-source.tif').write_bytes(b'raw')
            return {'requested_bounds_wgs84': list(req_bounds)}

        def fake_osm(req_bounds, destination, _cache, **_):
            destination.mkdir()
            (destination / 'asia_syria.gpkg').write_bytes(b's')
            (destination / 'asia_lebanon.gpkg').write_bytes(b'l')
            return {
                'requested_bounds_wgs84': list(req_bounds),
                'region_id': 'asia/syria',
                'extracts': [
                    {'region_id': 'asia/syria', 'file': 'asia_syria.gpkg'},
                    {'region_id': 'asia/lebanon', 'file': 'asia_lebanon.gpkg'},
                ],
            }

        def fake_crop(_source, _bounds, _resolution, destination, **_):
            destination.mkdir()
            (destination / 'heightmap.png').write_bytes(b'h')
            report = {'source': 'staging', 'source_sha256': 'a' * 64, 'raster_origin': 'northwest'}
            (destination / 'crop.json').write_text(json.dumps(report), encoding='utf-8')
            return report

        def fake_inspect(_source, destination):
            destination.mkdir()
            (destination / 'preview.png').write_bytes(b'p')
            report = {'source': 'staging'}
            (destination / 'geotiff.json').write_text(json.dumps(report), encoding='utf-8')
            return report

        def fake_render(gpkg_input, _dem, _bounds, destination, **options):
            seen_osm_input.append((gpkg_input, options['zoom'], options['road_detail']))
            destination.mkdir()
            (destination / 'surface.png').write_bytes(b's')
            (destination / 'strategic-grid-cells.json').write_text('[]', encoding='utf-8')
            report = {
                'source': 'staging', 'sources': ['staging1', 'staging2'], 'dem': 'staging',
                'tile_count': 1, 'grid_dimensions': {'width': 101, 'height': 101},
                'raster_origin': 'northwest',
            }
            (destination / 'osm-tiles.json').write_text(json.dumps(report), encoding='utf-8')
            return report

        with patch('warno_ag.geodata_import.download_copernicus_dem', fake_dem), \
             patch('warno_ag.geodata_import.download_osm_geopackage', fake_osm), \
             patch('warno_ag.geodata_import.crop_geotiff', fake_crop), \
             patch('warno_ag.geodata_import.inspect_geotiff', fake_inspect), \
             patch('warno_ag.geodata_import.render_osm_tiles', fake_render):
            report = import_geographic_map(bounds, self.root / 'syria4x', self.root / 'cache',
                                           scale=4, road_detail='major')
        self.assertEqual(report['scale'], 4)
        self.assertEqual(report['cell_size_m'], 6000)
        self.assertEqual(report['render']['sources'], ['../osm/asia_syria.gpkg', '../osm/asia_lebanon.gpkg'])
        self.assertEqual(len(seen_osm_input[0][0]), 2)
        self.assertIsNone(seen_osm_input[0][1])
        self.assertEqual(seen_osm_input[0][2], 'major')

    def test_cache_is_reused_only_when_receipt_matches_bytes_and_url(self):
        session = _Session()
        target = self.root / 'extract.zip'
        url = 'https://example.org/extract.gpkg.zip'
        record = _download(session, url, target, 100)
        self.assertEqual(record['sha256'], hashlib.sha256(b'OSMDEM').hexdigest())
        self.assertEqual(_download(session, url, target, 100), record)
        self.assertEqual(session.calls, 1)
        target.write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, 'changed'):
            _download(session, url, target, 100)

    def test_pipeline_reports_aligned_outputs_and_keeps_source_receipts(self):
        self._check_pipeline()

    def test_northwest_pipeline_uses_derived_bounds_for_every_asset(self):
        self._check_pipeline(requested_bounds=bounds_from_nw_corner('N 43°10.047’, E 040°26.556’'))

    def test_small_rectangle_keeps_fixed_grid_and_south_and_west_signs(self):
        self._check_pipeline(requested_bounds=(-.001, -.001, 0, 0))

    def _check_pipeline(self, requested_bounds=(32, 44, 34, 45)):
        seen_bounds = []
        render_options = {}

        def downloaded(bounds, destination, _cache, **_):
            seen_bounds.append(tuple(bounds))
            destination.mkdir()
            (destination / ('dem-source.tif' if destination.name == 'dem' else 'source.gpkg')).write_bytes(b'raw')
            return {'requested_bounds_wgs84': list(bounds)}

        def output_report(destination, name, report, assets):
            destination.mkdir()
            for filename in assets:
                (destination / filename).write_bytes(b'asset')
            (destination / name).write_text(json.dumps(report), encoding='utf-8')
            return report

        def cropped(_source, bounds, _resolution, destination, **_):
            seen_bounds.append(tuple(bounds))
            return output_report(destination, 'crop.json',
                                 {'source': 'staging', 'source_sha256': 'a' * 64,
                                  'raster_origin': 'northwest'},
                                 ['heightmap.png'])

        def inspected(_source, destination):
            return output_report(destination, 'geotiff.json', {'source': 'staging'},
                                 ['preview.png'])

        def rendered(_gpkg, _dem, bounds, destination, **options):
            seen_bounds.append(tuple(bounds))
            render_options.update(options)
            return output_report(destination, 'osm-tiles.json',
                                 {'source': 'staging', 'dem': 'staging', 'tile_count': 1,
                                  'grid_dimensions': dict(zip(('width', 'height'),
                                                             options.get('grid_dimensions', (101, 101)))),
                                  'raster_origin': 'northwest'},
                                 ['surface.png', 'strategic-grid-cells.json'])

        with patch('warno_ag.geodata_import.download_copernicus_dem', downloaded), \
             patch('warno_ag.geodata_import.download_osm_geopackage', downloaded), \
             patch('warno_ag.geodata_import.crop_geotiff', cropped), \
             patch('warno_ag.geodata_import.inspect_geotiff', inspected), \
             patch('warno_ag.geodata_import.render_osm_tiles', rendered):
            updates = []
            report = import_geographic_map(requested_bounds, self.root / 'result',
                                           self.root / 'cache', progress=lambda *p: updates.append(p))
        destination = self.root / 'result'
        self.assertEqual(report['surface'], 'surface/surface.png')
        self.assertEqual(report['raster_origin'], 'northwest')
        self.assertEqual(report['render']['source'], '../osm/source.gpkg')
        self.assertEqual(report['render']['dem'], '../dem/dem-source.tif')
        self.assertEqual(json.loads((destination / 'heightmap/crop.json').read_text())['source'],
                         '../dem/dem-source.tif')
        self.assertEqual(updates[-1][0], 100)
        self.assertEqual(json.loads((destination / 'geodata.json').read_text(encoding='utf-8')), report)
        self.assertEqual(seen_bounds, [tuple(report['bounds_wgs84'])] * 4)
        self.assertEqual(report['grid_coordinates'], 'grid_coordinates.json')
        coordinates = json.loads((destination / report['grid_coordinates']).read_text(encoding='utf-8'))
        self.assertEqual(coordinates['format'], 'agf-grid-coordinates/v1')
        self.assertEqual(coordinates['crs'], 'EPSG:4326')
        self.assertEqual(coordinates['raster_origin'], 'northwest')
        self.assertEqual(coordinates['index_base'], 0)
        self.assertEqual(coordinates['bounds_wgs84'], report['bounds_wgs84'])
        self.assertEqual(coordinates['dimensions'], report['render']['grid_dimensions'])
        self.assertEqual(coordinates['dimensions'], {'width': 101, 'height': 101})
        width, height = coordinates['dimensions']['width'], coordinates['dimensions']['height']
        self.assertEqual(len(coordinates['cells']), height)
        self.assertTrue(all(len(row) == width for row in coordinates['cells']))
        # Read each exported row/column through the renderer's geographic
        # transform, checking that centres (rather than corners) match it.
        from rasterio.transform import from_bounds, xy
        transform = from_bounds(*report['bounds_wgs84'], width, height)
        for row in range(height):
            for column in range(width):
                longitude, latitude = xy(transform, row, column, offset='center')
                centre = coordinates['cells'][row][column]
                self.assertAlmostEqual(centre['latitude'], latitude, places=12)
                self.assertAlmostEqual(centre['longitude'], longitude, places=12)
        self.assertEqual(report['bounds_wgs84'], list(requested_bounds))
        self.assertNotIn('strategic_grid', report)
        self.assertEqual(render_options['grid_dimensions'], (101, 101))
        with self.assertRaises(FileExistsError):
            import_geographic_map(requested_bounds, destination, self.root / 'cache')

    def test_download_reuses_geofabrik_flat_and_nested_region_url_alias(self):
        from warno_ag.geodata_download import _digest, _download
        cached = self.root / 'cache' / 'geofabrik' / 'syria-latest-free.gpkg.zip'
        cached.parent.mkdir(parents=True)
        cached.write_bytes(b'cached-syria-archive')
        receipt = cached.with_name(cached.name + '.source.json')
        receipt.write_text(json.dumps({
            'url': 'https://download.geofabrik.de/asia/syria-latest-free.gpkg.zip',
            'resolved_url': 'https://download.geofabrik.de/asia/syria-261116-free.gpkg.zip',
            'bytes': len(b'cached-syria-archive'),
            'sha256': _digest(cached),
        }), encoding='utf-8')
        record = _download(
            None,
            'https://download.geofabrik.de/asia/syria/syria-latest-free.gpkg.zip',
            cached,
            1024,
        )
        self.assertEqual(record['sha256'], _digest(cached))
        with self.assertRaises(ValueError):
            _download(
                None,
                'https://download.geofabrik.de/europe/syria/syria-latest-free.gpkg.zip',
                cached,
                1024,
            )


if __name__ == '__main__':
    unittest.main()
