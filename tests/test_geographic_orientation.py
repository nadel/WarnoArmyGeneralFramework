"""Geographic landmarks must stay north-up through real raster rendering."""
import json
import math
from pathlib import Path
import sqlite3
import struct
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image
import rasterio
from rasterio.transform import from_bounds
from shapely.geometry import LineString, box
import yaml

from warno_ag.geodata_import import bounds_from_nw_corner, import_geographic_map
from warno_ag.geotiff import crop_geotiff
from warno_ag.osm_tiles import MAX_RENDER_PIXELS, _tile_grid, render_osm_tiles, select_osm_zoom
from warno_ag.terrain_project import TerrainProject
from warno_ag.world_authoring import compile_world


class GeographicOrientationTests(unittest.TestCase):
    def test_surface_height_and_movement_cells_share_four_geographic_quadrants(self):
        self._check_quadrants()

    def test_rectangular_grid_preserves_landmarks_and_row_column_order(self):
        self._check_quadrants((7, 5))

    def _check_quadrants(self, grid_dimensions=None):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            bounds = [33, 44, 33.4, 44.4]
            dem = root / 'dem.tif'
            # Four different geographic landmarks: NW sea, NE mountain forest,
            # SW urban plateau, SE low plain. No framework helper constructs
            # this fixture's orientation: GeoTIFF's transform is north-up.
            heights = np.full((64, 64), 50, dtype='float32')
            heights[:32, :32] = 0
            heights[:32, 32:] = 100
            heights[32:, :32] = 80
            with rasterio.open(dem, 'w', driver='GTiff', width=64, height=64,
                               count=1, dtype='float32', crs='EPSG:4326',
                               transform=from_bounds(*bounds, 64, 64)) as target:
                target.write(heights, 1)
            gpkg = root / 'source.gpkg'
            with sqlite3.connect(gpkg) as db:
                tables = ['landuse_a', 'natural_a', 'water_a', 'buildings_a',
                          'waterways', 'railways', 'roads']
                for name in tables:
                    db.execute('CREATE TABLE gis_osm_' + name + '_free (geom BLOB, fclass TEXT, name TEXT)')
                def feature(polygon, kind):
                    header = b'GP' + bytes([0, 1]) + struct.pack('<i', 4326)
                    db.execute('INSERT INTO gis_osm_landuse_a_free VALUES (?, ?, ?)',
                               (header + polygon.wkb, kind, ''))
                feature(box(33.2, 44.2, 33.4, 44.4), 'forest')
                feature(box(33, 44, 33.2, 44.2), 'residential')
            db.close()
            crop = crop_geotiff(dem, bounds, 128, root / 'height', elevation_ceiling_m=200)
            grid_options = {'grid_dimensions': grid_dimensions} if grid_dimensions else {}
            render = render_osm_tiles(gpkg, dem, bounds, root / 'surface',
                                      zoom=8, surface_size=512, render_labels=False, **grid_options)
            grid_width, grid_height = grid_dimensions or (101, 101)
            self.assertEqual(render['grid_dimensions'], {'width': grid_width, 'height': grid_height})
            self.assertEqual(crop['raster_origin'], 'northwest')
            self.assertEqual(render['raster_origin'], 'northwest')
            cells = {(c['row'], c['column']): c['terrain'] for c in
                     json.loads((root / 'surface/strategic-grid-cells.json').read_text())}
            self.assertEqual(set(cells), {(row, column) for row in range(grid_height)
                                         for column in range(grid_width)})
            for row, column, expected in [(grid_height // 4, grid_width // 4, 'StrategicWater'),
                                          (grid_height // 4, 3 * grid_width // 4, 'StrategicForest'),
                                          (3 * grid_height // 4, grid_width // 4, 'StrategicUrban'),
                                          (3 * grid_height // 4, 3 * grid_width // 4, 'StrategicPlain')]:
                with self.subTest(row=row, column=column):
                    self.assertEqual(cells[row, column], expected)
            with Image.open(root / 'height/heightmap.png') as image:
                self.assertEqual(image.mode, 'I;16')
                for point, meters in [((32, 32), 0), ((96, 32), 100),
                                      ((32, 96), 80), ((96, 96), 50)]:
                    self.assertAlmostEqual(image.getpixel(point) / 65535 * 200, meters, delta=.01)
            with Image.open(root / 'surface/surface.png') as image:
                sea = image.getpixel((128, 128))
                plain = image.getpixel((384, 384))
                self.assertGreater(sea[2], sea[0])
                self.assertGreater(plain[0], plain[2])

    def _write_gpkg(self, path, *, landuse=(), buildings=(), roads=()):
        with sqlite3.connect(path) as db:
            tables = ['landuse_a', 'natural_a', 'water_a', 'buildings_a',
                      'waterways', 'railways', 'roads']
            for name in tables:
                db.execute('CREATE TABLE gis_osm_' + name + '_free (geom BLOB, fclass TEXT, name TEXT)')
            header = b'GP' + bytes([0, 1]) + struct.pack('<i', 4326)
            for geom, kind in landuse:
                db.execute('INSERT INTO gis_osm_landuse_a_free VALUES (?, ?, ?)',
                           (header + geom.wkb, kind, ''))
            for geom, kind in buildings:
                db.execute('INSERT INTO gis_osm_buildings_a_free VALUES (?, ?, ?)',
                           (header + geom.wkb, kind, ''))
            for geom, kind in roads:
                db.execute('INSERT INTO gis_osm_roads_free VALUES (?, ?, ?)',
                           (header + geom.wkb, kind, ''))
        db.close()

    def test_auto_zoom_selects_12_for_1x_mid_latitude_and_stays_under_pixel_limit_for_all_scales(self):
        syria_nw = "N 36°16.968', E 34°44.294'"
        abkhazia_nw = "N 43°10.047', E 040°26.556'"
        self.assertEqual(select_osm_zoom(bounds_from_nw_corner(syria_nw, scale=1)), 12)
        self.assertEqual(select_osm_zoom(bounds_from_nw_corner(abkhazia_nw, scale=1)), 12)
        for corner in (syria_nw, abkhazia_nw, "N 60°0', E 10°0'"):
            for scale in range(1, 7):
                with self.subTest(corner=corner, scale=scale):
                    bounds = bounds_from_nw_corner(corner, scale=scale)
                    zoom = select_osm_zoom(bounds)
                    self.assertTrue(8 <= zoom <= 13)
                    _, _, _, _, width, height = _tile_grid(*bounds, zoom)
                    self.assertLessEqual(width * height, MAX_RENDER_PIXELS)
                    if zoom < 13:
                        _, _, _, _, next_w, next_h = _tile_grid(*bounds, zoom + 1)
                        self.assertGreater(next_w * next_h, MAX_RENDER_PIXELS)

    def test_multi_extract_rendering_preserves_layer_order_across_overlaps(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            bounds = [33.0, 44.0, 33.4, 44.4]
            dem = root / 'dem.tif'
            heights = np.full((64, 64), 100, dtype='float32')
            with rasterio.open(dem, 'w', driver='GTiff', width=64, height=64,
                               count=1, dtype='float32', crs='EPSG:4326',
                               transform=from_bounds(*bounds, 64, 64)) as target:
                target.write(heights, 1)
            extract_a = root / 'extract_a.gpkg'
            extract_b = root / 'extract_b.gpkg'
            self._write_gpkg(
                extract_a,
                roads=[(LineString([(33.05, 44.2), (33.35, 44.2)]), 'motorway')],
                buildings=[(box(33.15, 44.25, 33.25, 44.35), 'building')],
            )
            self._write_gpkg(
                extract_b,
                landuse=[(box(33.0, 44.0, 33.4, 44.4), 'forest')],
            )
            ab = render_osm_tiles([extract_a, extract_b], dem, bounds, root / 'ab',
                                  zoom=9, surface_size=512, render_labels=False)
            ba = render_osm_tiles([extract_b, extract_a], dem, bounds, root / 'ba',
                                  zoom=9, surface_size=512, render_labels=False)
            self.assertEqual(len(ab['sources']), 2)
            self.assertEqual(len(ab['sources_sha256']), 2)
            self.assertEqual(ab['feature_counts']['roads'], 1)
            self.assertEqual(ab['feature_counts']['buildings'], 1)
            self.assertEqual(ab['feature_counts']['gis_osm_landuse_a_free'], 1)
            with Image.open(root / 'ab/surface.png') as img_ab, Image.open(root / 'ba/surface.png') as img_ba:
                self.assertEqual(img_ab.tobytes(), img_ba.tobytes())
                road_pixel = img_ab.getpixel((256, 256))
                forest_pixel = img_ab.getpixel((64, 448))
                self.assertGreater(road_pixel[0], road_pixel[1])
                self.assertGreater(forest_pixel[1], forest_pixel[0])

    def test_all_six_scales_round_trip_through_import_editor_campaign_compile_and_reference(self):
        from scripts import export_campaign_pawn_reference as exporter
        syria_nw = "N 36°16.968', E 34°44.294'"
        for scale in range(1, 7):
            with self.subTest(scale=scale), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                bounds = bounds_from_nw_corner(syria_nw, scale=scale)

                def local_dem(req_bounds, destination, _cache, **_):
                    destination.mkdir()
                    heights = np.full((32, 32), 120.0, dtype='float32')
                    with rasterio.open(destination / 'dem-source.tif', 'w', driver='GTiff',
                                       width=32, height=32, count=1, dtype='float32', crs='EPSG:4326',
                                       transform=from_bounds(*req_bounds, 32, 32)) as dst:
                        dst.write(heights, 1)
                    return {'requested_bounds_wgs84': list(req_bounds)}

                def local_osm(req_bounds, destination, _cache, **_):
                    destination.mkdir()
                    self._write_gpkg(destination / 'source.gpkg')
                    return {'requested_bounds_wgs84': list(req_bounds),
                            'extracts': [{'region_id': 'local', 'file': 'source.gpkg'}]}

                with patch('warno_ag.geodata_import.download_copernicus_dem', local_dem), \
                     patch('warno_ag.geodata_import.download_osm_geopackage', local_osm):
                    imported = import_geographic_map(
                        bounds, root / 'imported', root / 'cache',
                        resolution=128, surface_size=512, zoom=8, scale=scale)
                self.assertEqual(imported['scale'], scale)
                self.assertEqual(imported['cell_size_m'], 1500 * scale)

                project = TerrainProject.open(root / 'imported')
                self.assertEqual(project.world['georeference']['scale'], scale)
                project.export()
                reopened = TerrainProject.open(root / 'imported')
                self.assertEqual(reopened.world['georeference']['scale'], scale)

                campaign = root / 'campaign'
                (campaign / 'artwork').mkdir(parents=True)
                (campaign / 'campaign.yaml').write_text(yaml.safe_dump({
                    'id': f'scale_{scale}_campaign', 'turns': 10}), encoding='utf-8')
                (campaign / 'profile.yaml').write_text(yaml.safe_dump({
                    'bounds': [0, 0, 1310720, 1310720],
                    'strategic_map': {
                        'id': 'map_id', 'map_name': 'OldMap',
                        'dimensions': {'width': 101, 'height': 101},
                        'render_cases': {'width': 2, 'height': 2},
                        'bounds': [0, 0, 1310720, 1310720],
                        'default_terrain': 'StrategicPlain', 'tactical_policy': 'terrain_pool',
                    }}), encoding='utf-8')
                (campaign / 'world.yaml').write_text(yaml.safe_dump(reopened.world), encoding='utf-8')
                (campaign / 'map.yaml').write_text(yaml.safe_dump(reopened.map), encoding='utf-8')

                export_report = reopened.export_to_campaign(campaign)
                self.assertEqual(export_report['georeference']['scale'], scale)
                campaign_world = yaml.safe_load((campaign / 'world.yaml').read_text(encoding='utf-8'))
                self.assertEqual(campaign_world['georeference']['scale'], scale)
                geodata_export = json.loads((campaign / 'GEODATA.json').read_text(encoding='utf-8'))
                self.assertEqual(geodata_export['georeference']['scale'], scale)

                compiled_dir = root / 'build/world-source/compiled'
                compiled_world, _ = compile_world(campaign / 'world.yaml', compiled_dir)
                self.assertEqual(compiled_world['georeference']['scale'], scale)

                world_compiled_path = compiled_dir / 'world.compiled.json'
                build_root = root / 'build'
                exporter.write_json(build_root / 'world-source/world-source.json', {
                    'format': 'agf-world-source-v1',
                    'map_name': compiled_world['map_name'],
                    'compiled_world_sha256': exporter.file_sha256(world_compiled_path),
                    'source_inventory': {'HeightMap.png': 'c' * 64},
                })
                exporter.write_json(build_root / 'build/editor-package-report.json', {
                    'format': 'agf-editor-public-package/v1',
                    'steps': {'world_bake': {
                        'map_name': compiled_world['map_name'],
                        'bake_verified': True,
                        'prepared_source': str(build_root / 'world-source'),
                        'source_inventory': {'HeightMap.png': 'c' * 64},
                    }},
                })
                built_geo = exporter.built_georeference(
                    build_root,
                    {'adapter': {'strategic_map': {
                        'map_name': compiled_world['map_name'],
                        'bounds': compiled_world['bounds'],
                    }}},
                    {},
                )
                self.assertEqual(built_geo['scale'], scale)
                for actual, expected in zip(built_geo['bounds_wgs84'], bounds):
                    self.assertAlmostEqual(actual, expected, places=9)


if __name__ == '__main__':
    unittest.main()
