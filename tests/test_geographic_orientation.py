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
from shapely.geometry import LineString, MultiLineString, box
import yaml

from warno_ag.geodata_import import bounds_from_nw_corner, import_geographic_map
from warno_ag.geotiff import crop_geotiff
from warno_ag.osm_tiles import (MAX_RENDER_PIXELS, MOUNTAIN_PLAIN_SLOPE_DEG,
                                MOUNTAIN_SEMIURBAN_SLOPE_DEG, _tile_grid,
                                render_osm_tiles, select_osm_zoom)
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
            self._write_gpkg(
                gpkg, landuse=[(box(33.2, 44.2, 33.4, 44.4), 'forest'),
                               (box(33, 44, 33.2, 44.2), 'residential')],
                roads=[(MultiLineString([[(32.95, 44.31), (33.45, 44.31)],
                                         [(33.3, 44.12), (33.35, 44.12)]]), 'trunk_link')],
            )
            crop = crop_geotiff(dem, bounds, 128, root / 'height', elevation_ceiling_m=200)
            grid_options = {'grid_dimensions': grid_dimensions} if grid_dimensions else {}
            render = render_osm_tiles(gpkg, dem, bounds, root / 'surface',
                                      zoom=8, surface_size=512, render_labels=False, **grid_options)
            grid_width, grid_height = grid_dimensions or (101, 101)
            self.assertEqual(render['grid_dimensions'], {'width': grid_width, 'height': grid_height})
            self.assertEqual(crop['raster_origin'], 'northwest')
            self.assertEqual(render['raster_origin'], 'northwest')
            grid_cells = json.loads((root / 'surface/strategic-grid-cells.json').read_text())
            cells = {(c['row'], c['column']): c['terrain'] for c in grid_cells}
            self.assertEqual(set(cells), {(row, column) for row in range(grid_height)
                                         for column in range(grid_width)})
            for row, column, expected in [(grid_height // 4, grid_width // 4, 'StrategicWater'),
                                          (grid_height // 4, 3 * grid_width // 4, 'StrategicForest'),
                                          (3 * grid_height // 4, grid_width // 4, 'StrategicUrban'),
                                          (3 * grid_height // 4, 3 * grid_width // 4, 'StrategicPlain')]:
                with self.subTest(row=row, column=column):
                    self.assertEqual(cells[row, column], expected)
            north_road_row = int(.09 / .4 * grid_height)
            south_road_row = int(.28 / .4 * grid_height)
            north_crossing = {(north_road_row, column) for column in range(grid_width)}
            water_crossing = {cell for cell in north_crossing if cells[cell] == 'StrategicWater'}
            south_crossing = {(south_road_row, column)
                              for column in range(int(.3 / .4 * grid_width), int(.35 / .4 * grid_width) + 1)}
            self.assertTrue(water_crossing)
            expected_roads = (north_crossing - water_crossing) | south_crossing
            self.assertEqual({(c['row'], c['column']) for c in grid_cells if c.get('road')}, expected_roads)
            self.assertEqual(render['strategic_roads']['road_cells'], len(expected_roads))
            self.assertEqual(render['strategic_roads']['water_cells_skipped'], len(water_crossing))
            with Image.open(root / 'height/heightmap.png') as image:
                self.assertEqual(image.mode, 'I;16')
                for point, meters in [((32, 32), 0), ((96, 32), 100),
                                      ((32, 96), 80), ((96, 96), 50)]:
                    self.assertAlmostEqual(image.getpixel(point) / 65535 * 200, meters, delta=.01)
            with Image.open(root / 'surface/surface.png') as image:
                sea = image.getpixel((128, 56))
                plain = image.getpixel((384, 448))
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
                    west, south, east, north = req_bounds
                    latitude = north - (north - south) / 3
                    road = LineString([(west, latitude), (east, latitude)])
                    self._write_gpkg(destination / 'source.gpkg', roads=[(road, 'primary')])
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
                self.assertEqual({cell for cell, data in project.cells.items() if data.get('road')},
                                 {(33, column) for column in range(101)})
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
                campaign_map = yaml.safe_load((campaign / 'map.yaml').read_text(encoding='utf-8'))
                self.assertEqual(sum(cell.get('road', False) for cell in campaign_map['strategic_grid']['cells']), 101)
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

    def test_zoom_aware_road_detail_filters_styles_and_keeps_strategic_classes(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            bounds = [33.0, 44.0, 33.4, 44.4]
            dem = root / 'dem.tif'
            heights = np.full((64, 64), 500.0, dtype='float32')
            with rasterio.open(dem, 'w', driver='GTiff', width=64, height=64,
                               count=1, dtype='float32', crs='EPSG:4326',
                               transform=from_bounds(*bounds, 64, 64)) as target:
                target.write(heights, 1)

            empty_gpkg = root / 'empty.gpkg'
            self._write_gpkg(empty_gpkg, landuse=[(box(33.0, 44.0, 33.4, 44.4), 'forest')])

            roads_spec = [
                ('motorway', 44.36),
                ('motorway_link', 44.32),
                ('trunk', 44.28),
                ('trunk_link', 44.24),
                ('primary', 44.20),
                ('primary_link', 44.18),
                ('secondary', 44.16),
                ('tertiary', 44.12),
                ('tertiary_link', 44.10),
                ('residential', 44.08),
                ('service', 44.06),
                ('track_grade2', 44.04),
                ('footway', 44.02),
                ('steps', 44.01),
            ]
            roads_gpkg = root / 'roads.gpkg'
            self._write_gpkg(
                roads_gpkg,
                landuse=[(box(33.0, 44.0, 33.4, 44.4), 'forest')],
                roads=[(LineString([(33.05, lat), (33.35, lat)]), kind) for kind, lat in roads_spec],
            )

            def centerline_y(lat):
                return round((44.4 - lat) / 0.4 * 512)

            def render_case(name, gpkg_path, zoom, road_detail='auto'):
                return render_osm_tiles(
                    gpkg_path, dem, bounds, root / name,
                    zoom=zoom, surface_size=512, render_labels=False,
                    road_detail=road_detail,
                )

            base_10 = render_case('base_10', empty_gpkg, 10)
            z10_auto = render_case('z10_auto', roads_gpkg, 10)
            self.assertEqual(z10_auto['road_detail'], {'requested': 'auto', 'resolved': 'major'})
            self.assertEqual(z10_auto['feature_counts']['roads'], 7)

            base_11 = render_case('base_11', empty_gpkg, 11)
            z11_auto = render_case('z11_auto', roads_gpkg, 11)
            self.assertEqual(z11_auto['road_detail'], {'requested': 'auto', 'resolved': 'arterial'})
            self.assertEqual(z11_auto['feature_counts']['roads'], 9)

            base_12 = render_case('base_12', empty_gpkg, 12)
            z12_auto = render_case('z12_auto', roads_gpkg, 12)
            self.assertEqual(z12_auto['road_detail'], {'requested': 'auto', 'resolved': 'local'})
            self.assertEqual(z12_auto['feature_counts']['roads'], 12)

            z12_major = render_case('z12_major', roads_gpkg, 12, road_detail='major')
            self.assertEqual(z12_major['road_detail'], {'requested': 'major', 'resolved': 'major'})
            self.assertEqual(z12_major['feature_counts']['roads'], 7)

            z10_arterial = render_case('z10_arterial', roads_gpkg, 10, road_detail='arterial')
            self.assertEqual(z10_arterial['road_detail'], {'requested': 'arterial', 'resolved': 'arterial'})
            self.assertEqual(z10_arterial['feature_counts']['roads'], 9)

            z10_all = render_case('z10_all', roads_gpkg, 10, road_detail='all')
            self.assertEqual(z10_all['road_detail'], {'requested': 'all', 'resolved': 'all'})
            self.assertEqual(z10_all['feature_counts']['roads'], len(roads_spec))

            def grid_cells(case):
                return json.loads((root / case / 'strategic-grid-cells.json').read_text(encoding='utf-8'))

            baseline = grid_cells('base_10')
            classes = {'motorway', 'motorway_link', 'trunk', 'trunk_link', 'primary', 'primary_link'}
            expected_rows = {int((44.4 - lat) / .4 * 101) for kind, lat in roads_spec if kind in classes}
            expected_cells = {(row, column) for row in expected_rows for column in range(12, 89)}
            for case in ('z10_auto', 'z11_auto', 'z12_auto', 'z12_major', 'z10_arterial', 'z10_all'):
                with self.subTest(case=case):
                    cells = grid_cells(case)
                    self.assertEqual({(c['row'], c['column']) for c in cells if c.pop('road', False)}, expected_cells)
                    self.assertEqual(cells, baseline)
            self.assertEqual(set(z10_auto['strategic_roads']['classes']), classes)

            expected_visible = {
                ('z10_auto', 'base_10'): classes | {'secondary'},
                ('z11_auto', 'base_11'): classes | {'secondary', 'tertiary', 'tertiary_link'},
                ('z12_auto', 'base_12'): classes | {'secondary', 'tertiary', 'tertiary_link', 'residential',
                                                   'service', 'track_grade2'},
                ('z10_all', 'base_10'): {kind for kind, _ in roads_spec},
            }
            for (case_name, base_name), visible_kinds in expected_visible.items():
                with Image.open(root / case_name / 'surface.png') as rendered_img, \
                     Image.open(root / base_name / 'surface.png') as base_img:
                    for kind, lat in roads_spec:
                        y = centerline_y(lat)
                        row_rendered = [rendered_img.getpixel((x, dy))
                                        for dy in range(max(0, y - 1), min(512, y + 2))
                                        for x in range(120, 390, 30)]
                        row_base = [base_img.getpixel((x, dy))
                                    for dy in range(max(0, y - 1), min(512, y + 2))
                                    for x in range(120, 390, 30)]
                        with self.subTest(case=case_name, kind=kind):
                            if kind in visible_kinds:
                                self.assertNotEqual(row_rendered, row_base)
                            else:
                                self.assertEqual(row_rendered, row_base)

            with Image.open(root / 'z10_auto/surface.png') as z10_img:
                for link_lat in (44.32, 44.24):
                    pixel = z10_img.getpixel((256, centerline_y(link_lat)))
                    self.assertGreater(pixel[0], pixel[1])
                    self.assertGreater(pixel[1], pixel[2])

            for bad_detail in ('', 'minor', 'local', None, 123):
                with self.subTest(bad_detail=bad_detail), self.assertRaises(ValueError):
                    render_osm_tiles(roads_gpkg, dem, bounds, root / 'invalid',
                                     zoom=10, surface_size=512, road_detail=bad_detail)

            rtree_gpkg = root / 'rtree_roads.gpkg'
            with sqlite3.connect(rtree_gpkg) as db:
                db.execute(
                    'CREATE TABLE gis_osm_roads_free '
                    '(fid INTEGER PRIMARY KEY, geom BLOB, fclass TEXT, name TEXT)'
                )
                db.execute(
                    'CREATE TABLE rtree_gis_osm_roads_free_geom '
                    '(id INTEGER PRIMARY KEY, minx REAL, maxx REAL, miny REAL, maxy REAL)'
                )
                header = b'GP' + bytes([0, 1]) + struct.pack('<i', 4326)
                for row_id, (kind, lat) in enumerate(roads_spec, start=1):
                    line = LineString([(33.05, lat), (33.35, lat)])
                    min_x, min_y, max_x, max_y = line.bounds
                    db.execute(
                        'INSERT INTO gis_osm_roads_free VALUES (?, ?, ?, ?)',
                        (row_id, header + line.wkb, kind, ''),
                    )
                    db.execute(
                        'INSERT INTO rtree_gis_osm_roads_free_geom VALUES (?, ?, ?, ?, ?)',
                        (row_id, min_x, max_x, min_y, max_y),
                    )
            rtree_z10 = render_case('rtree_z10', rtree_gpkg, 10)
            self.assertEqual(rtree_z10['feature_counts']['roads'], 7)

            widths_by_zoom = {}
            for zoom_level in (10, 11, 12):
                mosaic_name = f'width_z{zoom_level}'
                render_case(mosaic_name, roads_gpkg, zoom_level, road_detail='major')
                with Image.open(root / mosaic_name / 'tile-mosaic.png') as mosaic:
                    mid_x = mosaic.width // 2
                    orange_rows = [
                        y for y in range(mosaic.height // 3)
                        if (lambda px: px[0] - px[2] > 60)(mosaic.getpixel((mid_x, y)))
                    ]
                    widths_by_zoom[zoom_level] = len(orange_rows)
            self.assertLess(widths_by_zoom[10], widths_by_zoom[11])
            self.assertLess(widths_by_zoom[11], widths_by_zoom[12])

    def test_road_draw_order_renders_major_highways_over_minor_roads(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            bounds = [33.0, 44.0, 33.4, 44.4]
            dem = root / 'dem.tif'
            heights = np.full((64, 64), 100.0, dtype='float32')
            with rasterio.open(dem, 'w', driver='GTiff', width=64, height=64,
                               count=1, dtype='float32', crs='EPSG:4326',
                               transform=from_bounds(*bounds, 64, 64)) as target:
                target.write(heights, 1)

            extract_major = root / 'major.gpkg'
            extract_minor = root / 'minor.gpkg'
            self._write_gpkg(extract_major, roads=[
                (LineString([(33.05, 44.2), (33.35, 44.2)]), 'motorway'),
            ])
            self._write_gpkg(extract_minor, roads=[
                (LineString([(33.2, 44.05), (33.2, 44.35)]), 'residential'),
                (LineString([(33.15, 44.05), (33.15, 44.35)]), 'primary'),
            ])

            ab = render_osm_tiles([extract_major, extract_minor], dem, bounds, root / 'ab',
                                  zoom=12, surface_size=512, render_labels=False)
            ba = render_osm_tiles([extract_minor, extract_major], dem, bounds, root / 'ba',
                                  zoom=12, surface_size=512, render_labels=False)
            self.assertEqual(ab['feature_counts']['roads'], 3)
            self.assertEqual(ba['feature_counts']['roads'], 3)
            with Image.open(root / 'ab/surface.png') as img_ab, \
                 Image.open(root / 'ba/surface.png') as img_ba:
                self.assertEqual(img_ab.tobytes(), img_ba.tobytes())
                motorway_over_residential = img_ab.getpixel((256, 256))
                motorway_over_primary = img_ab.getpixel((192, 256))
                self.assertGreater(motorway_over_residential[0] - motorway_over_residential[2], 80)
                self.assertGreater(motorway_over_primary[0] - motorway_over_primary[2], 80)

    def test_slope_classification_promotes_rugged_mountains_without_affecting_flat_plateaus(self):
        self.assertEqual(MOUNTAIN_PLAIN_SLOPE_DEG, 8.0)
        self.assertEqual(MOUNTAIN_SEMIURBAN_SLOPE_DEG, 10.0)
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            bounds = [35.0, 33.0, 35.4, 33.4]
            grid_dims = (4, 4)
            cell_px = 64
            size_px = 4 * cell_px
            lon_span_m = 0.1 * (math.pi / 180.0) * 6378137.0 * math.cos(math.radians(33.2))
            lat_span_m = 0.1 * (math.pi / 180.0) * 6378137.0
            dx_m = lon_span_m / cell_px
            dy_m = lat_span_m / cell_px

            def apply_ridge_x(array, row, col, target_deg, base=100.0):
                step_m = math.tan(math.radians(target_deg)) * dx_m
                profile = base + step_m * (cell_px // 2 - np.abs(np.arange(cell_px) - cell_px // 2))
                array[row * cell_px:(row + 1) * cell_px, col * cell_px:(col + 1) * cell_px] = profile[None, :]

            plateau_dem = root / 'plateau.tif'
            with rasterio.open(plateau_dem, 'w', driver='GTiff', width=size_px, height=size_px,
                               count=1, dtype='float32', crs='EPSG:4326',
                               transform=from_bounds(*bounds, size_px, size_px)) as dst:
                dst.write(np.full((size_px, size_px), 900.0, dtype='float32'), 1)

            empty_gpkg = root / 'empty.gpkg'
            self._write_gpkg(empty_gpkg)
            plateau_report = render_osm_tiles(
                empty_gpkg, plateau_dem, bounds, root / 'plateau_out',
                zoom=10, surface_size=512, render_labels=False, grid_dimensions=grid_dims,
            )
            self.assertEqual(plateau_report['mountain_forest_cells'], 0)
            self.assertEqual(plateau_report['terrain_cells'], {'StrategicPlain': 16})

            heights = np.full((size_px, size_px), 100.0, dtype='float32')
            apply_ridge_x(heights, 0, 1, 9.2)
            apply_ridge_x(heights, 0, 2, 12.5)
            apply_ridge_x(heights, 1, 0, 9.2)
            apply_ridge_x(heights, 1, 1, 12.5)
            apply_ridge_x(heights, 1, 2, 12.5)
            apply_ridge_x(heights, 2, 0, 12.5)

            r0, r1 = 2 * cell_px, 3 * cell_px
            c0, c1 = 1 * cell_px, 2 * cell_px
            heights[r0:r0 + 44, c0:c1] = 0.0
            step_water_m = math.tan(math.radians(45.0)) * dy_m
            water_ridge = 1.0 + step_water_m * (9 - np.abs(np.arange(20) - 9))
            heights[r0 + 44:r1, c0:c1] = water_ridge[:, None]

            slope_dem = root / 'slope.tif'
            with rasterio.open(slope_dem, 'w', driver='GTiff', width=size_px, height=size_px,
                               count=1, dtype='float32', crs='EPSG:4326',
                               transform=from_bounds(*bounds, size_px, size_px)) as dst:
                dst.write(heights, 1)

            def cell_box(row, col, frac=1.0):
                west, south, east, north = bounds
                cw = (east - west) / 4
                ch = (north - south) / 4
                cx0 = west + col * cw
                cy1 = north - row * ch
                margin_w = cw * (1.0 - frac) / 2.0
                margin_h = ch * (1.0 - frac) / 2.0
                return box(cx0 + margin_w, cy1 - ch + margin_h, cx0 + cw - margin_w, cy1 - margin_h)

            landuse = [
                (cell_box(1, 0, 0.5), 'residential'),
                (cell_box(1, 1, 0.5), 'residential'),
                (cell_box(1, 2), 'residential'),
                (cell_box(2, 0), 'forest'),
            ]
            buildings = [
                (cell_box(1, 2, 0.7), 'building'),
            ]
            feature_gpkg = root / 'features.gpkg'
            self._write_gpkg(feature_gpkg, landuse=landuse, buildings=buildings)

            report = render_osm_tiles(
                feature_gpkg, slope_dem, bounds, root / 'slope_out',
                zoom=10, surface_size=512, render_labels=False, grid_dimensions=grid_dims,
            )
            cells = {(c['row'], c['column']): c['terrain'] for c in
                     json.loads((root / 'slope_out/strategic-grid-cells.json').read_text(encoding='utf-8'))}
            self.assertEqual(cells[(0, 0)], 'StrategicPlain')
            self.assertEqual(cells[(0, 1)], 'StrategicForest')
            self.assertEqual(cells[(0, 2)], 'StrategicForest')
            self.assertEqual(cells[(1, 0)], 'StrategicSemiUrban')
            self.assertEqual(cells[(1, 1)], 'StrategicForest')
            self.assertEqual(cells[(1, 2)], 'StrategicUrban')
            self.assertEqual(cells[(2, 0)], 'StrategicForest')
            self.assertEqual(cells[(2, 1)], 'StrategicWater')
            self.assertEqual(report['mountain_forest_cells'], 3)


if __name__ == '__main__':
    unittest.main()
