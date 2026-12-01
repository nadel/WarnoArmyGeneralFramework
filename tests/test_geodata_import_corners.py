"""Pasted DDM corners, rectangle validation and the recommended CLI settings."""
import contextlib
import io
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from warno_ag.__main__ import main
from warno_ag.geodata_import import bounds_from_corners, bounds_from_nw_corner, cli_progress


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
            'zoom': None, 'progress': cli_progress})
        self.assertEqual(json.loads(output.getvalue()), {'surface': 'surface/surface.png'})

    def test_two_corner_cli_accepts_explicit_zoom(self):
        with patch('sys.argv', ['warno_ag', 'geodata-import-corners', 'my-region', SE, NW, '--zoom', '11']), \
             patch('warno_ag.geodata_import.import_geographic_map', return_value={}) as importer, \
             contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(), 0)
        self.assertEqual(importer.call_args.kwargs['zoom'], 11)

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


class NorthwestGridTests(unittest.TestCase):
    def test_extends_101_cells_east_and_south_and_keeps_northwest_anchor(self):
        for corner, anchor in (
                ('N 43°10.047’, E 040°26.556’', (40 + 26.556 / 60, 43 + 10.047 / 60)),
                ('S 44°30’, W 100°15’', (-100.25, -44.5)),
                ('N 0°30’, W 0°30’', (-.5, .5)),
                ('N 60°0’, E 170°0’', (170, 60))):
            with self.subTest(corner=corner):
                west, south, east, north = bounds_from_nw_corner(corner)
                self.assertEqual((west, north), anchor)
                self.assertGreater(east, west)
                self.assertLess(south, north)
                # Measure independently through GDAL's spherical EQC transform.
                from rasterio.warp import transform
                crs = (f'+proj=eqc +lat_ts={(north + south) / 2} '
                       f'+lat_0={north} +lon_0={west} +R=6378137 +units=m +no_defs')
                xs, ys = transform('EPSG:4326', crs, [west, east], [north, south])
                self.assertAlmostEqual(xs[1] - xs[0], 151500, places=6)
                self.assertAlmostEqual(ys[0] - ys[1], 151500, places=6)

    def test_northwest_cli_uses_same_pipeline_and_settings(self):
        corner = 'N 43°10.047’, E 040°26.556’'
        with patch('sys.argv', ['warno_ag', 'geodata-import-nw-corner', 'abkhazia', corner]), \
             patch('warno_ag.geodata_import.import_geographic_map', return_value={}) as importer, \
             contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(), 0)
        importer.assert_called_once_with(
            bounds_from_nw_corner(corner, scale=1), Path('artifacts/abkhazia'), 'artifacts/geodata-cache',
            resolution=2048, surface_size=4096, elevation_ceiling_m=1200,
            zoom=None, progress=cli_progress, scale=1)

    def test_all_six_scales_compute_expected_ground_extents_and_syria_4x_footprint(self):
        from rasterio.warp import transform
        syria_nw = "N 36°16.968', E 34°44.294'"
        syria_4x = bounds_from_nw_corner(syria_nw, scale=4)
        for actual, expected in zip(syria_4x, [34.73823333, 30.83900938, 41.27105398, 36.28280000]):
            self.assertAlmostEqual(actual, expected, places=8)
        self.assertEqual(bounds_from_nw_corner(syria_nw), bounds_from_nw_corner(syria_nw, scale=1))
        for scale in range(1, 7):
            with self.subTest(scale=scale):
                west, south, east, north = bounds_from_nw_corner(syria_nw, scale=scale)
                crs = (f'+proj=eqc +lat_ts={(north + south) / 2} '
                       f'+lat_0={north} +lon_0={west} +R=6378137 +units=m +no_defs')
                xs, ys = transform('EPSG:4326', crs, [west, east], [north, south])
                expected_extent = 101 * 1500 * scale
                self.assertAlmostEqual(xs[1] - xs[0], expected_extent, places=5)
                self.assertAlmostEqual(ys[0] - ys[1], expected_extent, places=5)

    def test_northwest_cli_forwards_scale_and_optional_zoom(self):
        syria_nw = "N 36°16.968', E 34°44.294'"
        with patch('sys.argv', ['warno_ag', 'geodata-import-nw-corner', 'syria-4x', syria_nw,
                                '--scale', '4', '--zoom', '10']), \
             patch('warno_ag.geodata_import.import_geographic_map', return_value={}) as importer, \
             contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(), 0)
        importer.assert_called_once_with(
            bounds_from_nw_corner(syria_nw, scale=4), Path('artifacts/syria-4x'), 'artifacts/geodata-cache',
            resolution=2048, surface_size=4096, elevation_ceiling_m=1200,
            zoom=10, progress=cli_progress, scale=4)

    def test_rejects_invalid_scale_and_zoom_before_importing(self):
        syria_nw = "N 36°16.968', E 34°44.294'"
        for bad_scale in (0, 7, -1, 1.5, True, False, '4'):
            with self.subTest(python_scale=bad_scale), self.assertRaises(ValueError):
                bounds_from_nw_corner(syria_nw, scale=bad_scale)
        for cli_extra in (['--scale', '0'], ['--scale', '7'], ['--scale', '-1'],
                          ['--scale', '1.5'], ['--scale', 'True'], ['--scale', 'four'],
                          ['--zoom', '7'], ['--zoom', '14'], ['--zoom', 'abc']):
            with self.subTest(cli_extra=cli_extra), \
                 patch('sys.argv', ['warno_ag', 'geodata-import-nw-corner', 'syria', syria_nw, *cli_extra]), \
                 patch('warno_ag.geodata_import.import_geographic_map') as importer, \
                 contextlib.redirect_stderr(io.StringIO()), \
                 self.assertRaises(SystemExit) as raised:
                main()
            self.assertEqual(raised.exception.code, 2)
            importer.assert_not_called()

    def test_rejects_invalid_corner_or_derived_bounds_before_importing(self):
        for name, corner in (('region', 'bad coordinates'),
                             ('../region', NW), ('nested/region', NW),
                             ('nested\\region', NW), ('C:region', NW),
                             ('region', 'N 43°60’, E 040°0’'),
                             ('region', 'N 90°0’, E 040°0’'),
                             ('region', 'S 84°0’, E 040°0’'),
                             ('region', 'N 43°0’, E 179°30’'),
                             ('region', 'N 70°0’, E 040°0’')):
            with self.subTest(name=name, corner=corner), \
                 patch('sys.argv', ['warno_ag', 'geodata-import-nw-corner', name, corner]), \
                 patch('warno_ag.geodata_import.import_geographic_map') as importer, \
                 contextlib.redirect_stderr(io.StringIO()), \
                 self.assertRaises(SystemExit) as raised:
                main()
            self.assertEqual(raised.exception.code, 2)
            importer.assert_not_called()

    def test_two_corner_cli_accepts_rectangle_smaller_than_one_metric_cell(self):
        with patch('sys.argv', ['warno_ag', 'geodata-import-corners', 'tiny',
                                'N 43°0’, E 039°0’', 'N 43°0.001’, E 039°0.001’']), \
             patch('warno_ag.geodata_import.import_geographic_map', return_value={}) as importer, \
             contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(), 0)
        self.assertEqual(importer.call_args.args[0], (39, 43, 39 + .001 / 60, 43 + .001 / 60))

    def test_geodata_clis_forward_explicit_road_detail_and_reject_invalid_values(self):
        syria_nw = "N 36°16.968', E 34°44.294'"
        for argv, expected_detail in (
                (['warno_ag', 'geodata-import', '39', '42', '41', '43',
                  'artifacts/custom', '--cache', 'artifacts/custom-cache',
                  '--road-detail', 'major'], 'major'),
                (['warno_ag', 'geodata-import-corners', 'my-region', SE, NW,
                  '--road-detail', 'arterial'], 'arterial'),
                (['warno_ag', 'geodata-import-nw-corner', 'syria-4x', syria_nw,
                  '--scale', '4', '--road-detail', 'all'], 'all'),
        ):
            with self.subTest(argv=argv), \
                 patch('sys.argv', argv), \
                 patch('warno_ag.geodata_import.import_geographic_map', return_value={}) as importer, \
                 contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(), 0)
            self.assertEqual(importer.call_args.kwargs['road_detail'], expected_detail)

        for bad_argv in (
                ['warno_ag', 'geodata-import', '39', '42', '41', '43',
                 'artifacts/custom', '--cache', 'artifacts/custom-cache', '--road-detail', 'local'],
                ['warno_ag', 'geodata-import-corners', 'my-region', SE, NW, '--road-detail', 'minor'],
                ['warno_ag', 'geodata-import-nw-corner', 'syria-4x', syria_nw, '--road-detail', 'none'],
        ):
            with self.subTest(bad_argv=bad_argv), \
                 patch('sys.argv', bad_argv), \
                 patch('warno_ag.geodata_import.import_geographic_map') as importer, \
                 contextlib.redirect_stderr(io.StringIO()), \
                 self.assertRaises(SystemExit) as raised:
                main()
            self.assertEqual(raised.exception.code, 2)
            importer.assert_not_called()


if __name__ == '__main__':
    unittest.main()
