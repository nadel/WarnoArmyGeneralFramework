"""Pasted DDM corners, rectangle validation and the recommended CLI settings."""
import contextlib
import io
import json
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from warno_ag.__main__ import main
from warno_ag.geodata_import import (bounds_from_corners, cli_progress, fit_grid_to_bounds,
                                    import_geographic_map)


NW = 'N 43°42.257’, E 039°07.450’'
SE = 'N 42°00.991’, E 041°45.879’'
EXPECTED = (39.12416666666667, 42.01651666666667, 41.76465, 43.704283333333336)


class GeodataCornersTests(unittest.TestCase):
    def assertBoundsAlmostEqual(self, actual, expected):
        for value, reference in zip(actual, expected):
            self.assertAlmostEqual(value, reference, places=9)

    def test_converts_decimal_minutes_and_orders_either_pair_of_opposite_corners(self):
        ne = 'N 43°42.257’, E 041°45.879’'
        sw = 'N 42°00.991’, E 039°07.450’'
        for first, second in ((NW, SE), (SE, NW), (ne, sw), (sw, ne)):
            with self.subTest(first=first, second=second):
                self.assertBoundsAlmostEqual(bounds_from_corners(first, second), EXPECTED)

    def test_accepts_pasted_minute_marks_case_and_whitespace(self):
        for mark in ("'", '′', '‘', '’'):
            with self.subTest(mark=mark):
                first = f'  n 43 ° 42.257{mark} , e 039 ° 07.450{mark}  '
                self.assertBoundsAlmostEqual(bounds_from_corners(first, SE), EXPECTED)

    def test_applies_south_and_west_signs_before_ordering(self):
        self.assertBoundsAlmostEqual(bounds_from_corners(
            'S 42°00.991’, W 041°45.879’', 'S 43°42.257’, W 039°07.450’'),
            (-EXPECTED[2], -EXPECTED[3], -EXPECTED[0], -EXPECTED[1]))
        self.assertEqual(bounds_from_corners('N 1°0’, E 1°0’', 'S 1°0’, W 1°0’'),
                         (-1, -1, 1, 1))

    def test_rejects_malformed_or_out_of_range_coordinates(self):
        for corner in ('', '43.704283, 39.124167',
                       'N 43°42.257’ E 039°07.450’',
                       'E 43°42.257’, N 039°07.450’',
                       'N 43°42’15”, E 039°07.450’',
                       'N 43°60.000’, E 039°07.450’',
                       'N 43°42.257’, E 039°60.000’',
                       'N 91°0’, E 039°07.450’',
                       'N 43°42.257’, E 180°0.001’',
                       'N 43°NaN’, E 039°07.450’',
                       NW + ' trailing text'):
            with self.subTest(corner=corner), self.assertRaises(ValueError):
                bounds_from_corners(corner, SE)

    def test_reuses_importer_rectangle_limits(self):
        self.assertEqual(bounds_from_corners('N 40°0’, E 39°0’', 'N 43°0’, E 42°0’'),
                         (39, 40, 42, 43))
        for first, second in ((NW, 'N 42°00.991’, E 042°45.879’'),
                              ('N 40°0’, E 39°0’', 'N 43°0.001’, E 40°0’'),
                              (NW, NW),
                              ('N 43°0’, E 39°0’', 'N 43°0’, E 40°0’'),
                              ('N 43°0’, E 39°0’', 'N 42°0’, E 39°0’'),
                              ('N 85°0’, E 39°0’', 'N 84°0’, E 40°0’')):
            with self.subTest(first=first, second=second), self.assertRaises(ValueError):
                bounds_from_corners(first, second)

    def test_cli_delegates_to_existing_pipeline_with_recommended_settings(self):
        output = io.StringIO()
        with patch('sys.argv', ['warno_ag', 'geodata-import-corners', 'my-region', SE, NW]), \
             patch('warno_ag.geodata_import.import_geographic_map',
                   return_value={'surface': 'surface/surface.png'}) as importer, \
             contextlib.redirect_stdout(output):
            self.assertEqual(main(), 0)
        bounds, destination, cache = importer.call_args.args
        self.assertBoundsAlmostEqual(bounds, EXPECTED)
        self.assertEqual(destination, Path('artifacts/my-region'))
        self.assertEqual(cache, 'artifacts/geodata-cache')
        self.assertEqual(importer.call_args.kwargs, {
            'resolution': 2048, 'surface_size': 4096, 'elevation_ceiling_m': 1200,
            'zoom': 12, 'progress': cli_progress, 'cell_size_m': 1500})
        self.assertEqual(json.loads(output.getvalue()), {'surface': 'surface/surface.png'})

    def test_cli_reports_invalid_input_before_importing(self):
        for name, first, second, error in (
                ('region', NW, 'N 42°00.991’, E 042°45.879’', 'three degrees'),
                ('region', 'bad coordinates', SE, 'degrees and decimal minutes'),
                ('../region', NW, SE, 'subregion_name'),
                ('nested/region', NW, SE, 'subregion_name'),
                ('nested\\region', NW, SE, 'subregion_name'),
                ('C:region', NW, SE, 'subregion_name')):
            with self.subTest(name=name, first=first, second=second):
                stderr = io.StringIO()
                with patch('sys.argv', ['warno_ag', 'geodata-import-corners', name, first, second]), \
                     patch('warno_ag.geodata_import.import_geographic_map') as importer, \
                     contextlib.redirect_stderr(stderr), \
                     self.assertRaises(SystemExit) as raised:
                    main()
                self.assertEqual(raised.exception.code, 2)
                self.assertIn(error, stderr.getvalue())
                importer.assert_not_called()

    def test_original_cli_keeps_its_defaults(self):
        with patch('sys.argv', ['warno_ag', 'geodata-import', '39', '42', '41', '43',
                                'artifacts/custom', '--cache', 'artifacts/custom-cache']), \
             patch('warno_ag.geodata_import.import_geographic_map', return_value={}) as importer, \
             contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(), 0)
        importer.assert_called_once_with(
            [39, 42, 41, 43], 'artifacts/custom', 'artifacts/custom-cache',
            resolution=2048, surface_size=4096, elevation_ceiling_m=1600,
            zoom=12, progress=cli_progress)


class MetricGridTests(unittest.TestCase):
    def test_trims_east_and_south_to_whole_1500_m_cells(self):
        # Check the projection distances independently from GDAL's transforms.
        radius = 6378137.0
        for bounds in (EXPECTED, (0, 0, .1, .1), (-.02, -.03, .08, .04),
                       (170, -45, 170.1, -44.9), (179.8, 43, 179.99, 43.1),
                       (-.1, 83, .1, 83.1)):
            with self.subTest(bounds=bounds):
                west, south, east, north = bounds
                reference = math.radians((north + south) / 2)
                width = radius * math.cos(reference) * math.radians(east - west)
                height = radius * math.radians(north - south)
                grid = fit_grid_to_bounds(bounds)
                columns, rows = math.floor(width / 1500), math.floor(height / 1500)
                self.assertEqual(grid['dimensions'], {'width': columns, 'height': rows})
                self.assertEqual(grid['extent_m'], {'width': columns * 1500, 'height': rows * 1500})
                self.assertAlmostEqual(grid['requested_extent_m']['width'], width, places=6)
                self.assertAlmostEqual(grid['requested_extent_m']['height'], height, places=6)
                w, s, e, n = grid['bounds_wgs84']
                self.assertEqual((w, n), (west, north))
                self.assertGreaterEqual(s, south)
                self.assertLessEqual(e, east)
                self.assertAlmostEqual(radius * math.cos(reference) * math.radians(e - w),
                                       columns * 1500, places=6)
                self.assertAlmostEqual(radius * math.radians(n - s), rows * 1500, places=6)
                for trimmed in grid['trimmed_m'].values():
                    self.assertGreaterEqual(trimmed, 0)
                    self.assertLess(trimmed, 1500)
                self.assertEqual(grid['requested_bounds_wgs84'], list(bounds))
                self.assertEqual(grid['anchor'], 'northwest')
                self.assertEqual(grid['cell_size_m'], 1500)

    def test_keeps_exact_cell_boundaries_and_rounds_down_near_them(self):
        for width, height, dimensions in ((4500, 3000, {'width': 3, 'height': 2}),
                                           (4499.9, 2999.9, {'width': 2, 'height': 1}),
                                           (1500, 1500, {'width': 1, 'height': 1})):
            with self.subTest(width=width, height=height):
                longitude_span = math.degrees(width / 6378137.0)
                latitude_span = math.degrees(height / 6378137.0)
                bounds = (0, -latitude_span / 2, longitude_span, latitude_span / 2)
                grid = fit_grid_to_bounds(bounds)
                self.assertEqual(grid['dimensions'], dimensions)

    def test_rejects_subcell_rectangles_before_downloads_or_creating_output(self):
        with tempfile.TemporaryDirectory() as temporary:
            destination = Path(temporary) / 'new-parent' / 'result'
            for bounds in ((0, 0, .001, .1), (0, 0, .1, .001)):
                with self.subTest(bounds=bounds), \
                     patch('warno_ag.geodata_import.download_copernicus_dem') as dem, \
                     patch('warno_ag.geodata_import.download_osm_geopackage') as osm, \
                     self.assertRaisesRegex(ValueError, 'at least one 1500 m cell'):
                    import_geographic_map(bounds, destination, Path(temporary) / 'cache', cell_size_m=1500)
                dem.assert_not_called()
                osm.assert_not_called()
                self.assertFalse(destination.parent.exists())

    def test_cli_reports_subcell_rectangle_cleanly(self):
        with patch('sys.argv', ['warno_ag', 'geodata-import-corners', 'tiny',
                                'N 43°0’, E 039°0’', 'N 43°0.001’, E 039°0.001’']), \
             contextlib.redirect_stderr(io.StringIO()) as stderr, \
             self.assertRaises(SystemExit) as raised:
            main()
        self.assertEqual(raised.exception.code, 2)
        self.assertIn('at least one 1500 m cell', stderr.getvalue())

    def test_rejects_invalid_cell_sizes(self):
        for size in (0, -1500, float('nan'), float('inf'), True, '1500'):
            with self.subTest(size=size), self.assertRaisesRegex(ValueError, 'finite positive'):
                fit_grid_to_bounds(EXPECTED, size)


if __name__ == '__main__':
    unittest.main()
