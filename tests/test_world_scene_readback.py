import math
import struct
import unittest

import zstandard

from warno_ag.world_scene_readback import read_point_lbh, verify_point_lbh


def point(symbol, position, rotation=None, *, group=False, kind=0x40):
    flags = symbol << 12 | kind | int(group)
    if rotation is None:
        return struct.pack('<I3f', flags, *position)
    angle = math.radians(rotation)
    x, y, z = position
    return struct.pack('<I6f', flags | 0x10, math.cos(angle), -math.sin(angle), x, y, 1, z)


def scene(cells, groups=()):
    """Build a small v10 scene with separate root and grouped point ranges."""
    body = bytearray(112)

    def records(rows):
        headers = []
        for origin, points in rows:
            raw = b''.join(points)
            headers.append(struct.pack('<6f7I', *origin, 0, 0, 0, 0,
                                       1, 0, 0, len(body), len(raw), 0, 0))
            body.extend(raw)
        offset = len(body)
        table = b''.join(headers)
        body.extend(table)
        return offset, len(table)

    cell_offset, cell_bytes = records(cells)
    group_offset, group_bytes = records([((0, 0), points) for points in groups])
    names = [b'House_Stock', b'Tree_Stock']
    symbol_offset = len(body)
    text = b''.join(names)
    relative = 0
    for name in names:
        body.extend(struct.pack('<IHH', relative, len(name), 0))
        relative += len(name)
    text_offset = len(body)
    body.extend(text)
    struct.pack_into('<4I', body, 16, symbol_offset, len(names) * 8, text_offset, len(text))
    header = bytearray(64)
    struct.pack_into('<4sI', header, 0, b'LBH0', 10)
    struct.pack_into('<4I', header, 36, cell_offset, cell_bytes, group_offset, group_bytes)
    struct.pack_into('<I', header, 60, len(body))
    return bytes(header) + zstandard.ZstdCompressor().compress(body)


def placement(position, rotation=0, asset='House_Stock'):
    return {'asset': asset, 'native_position': position, 'rotation_degrees': rotation, 'scale': 1.0}


class WorldSceneReadbackTests(unittest.TestCase):
    def test_direct_identity_and_rotated_points(self):
        raw = scene([((100, 200), [point(0, [1, 2, 3]), point(1, [4, 5, 6], 90, kind=0x80)])])
        expected = [placement([101, 202, 3]), placement([104, 205, 6], 90, 'Tree_Stock')]
        report = verify_point_lbh(raw, expected)
        self.assertEqual(report['instances_verified'], 2)
        self.assertEqual(report['spatial_cell_duplicates'], 0)

    def test_translated_groups_expand_and_preserve_child_transforms(self):
        for kind in (0x40, 0x80):
            with self.subTest(kind=kind):
                raw = scene([((100, 200), [point(0, [10, 20, 30], group=True, kind=kind)])],
                            [[point(1, [-2, 3, 4], 90), point(0, [5, 6, 7])]])
                expected = [placement([108, 223, 34], 90, 'Tree_Stock'), placement([115, 226, 37])]
                self.assertEqual(verify_point_lbh(raw, expected)['instances_verified'], 2)
                self.assertEqual(read_point_lbh(raw)['point_cells'], [[100, 200], [100, 200]])

    def test_invalid_or_nested_group_references_are_rejected(self):
        for raw in (
            scene([((0, 0), [point(1, [0, 0, 0], group=True)])], [[point(0, [0, 0, 0])]]),
            scene([((0, 0), [point(0, [0, 0, 0], group=True)])], [[point(0, [0, 0, 0], group=True)]]),
        ):
            with self.assertRaisesRegex(ValueError, 'group reference'):
                read_point_lbh(raw)

    def test_group_table_cannot_overlap_root_metadata(self):
        raw = bytearray(scene([((0, 0), [point(0, [0, 0, 0])])], [[point(0, [0, 0, 0])]]))
        struct.pack_into('<I', raw, 44, struct.unpack_from('<I', raw, 36)[0])
        with self.assertRaisesRegex(ValueError, 'group layout'):
            read_point_lbh(bytes(raw))

    def test_unrecognized_transform_flags_still_fail_closed(self):
        raw = scene([((0, 0), [struct.pack('<I3f', 0x42, 0, 0, 0)])])
        with self.assertRaisesRegex(ValueError, 'transform flags'):
            read_point_lbh(raw)

    def test_cell_relative_rounding_and_identity_rotation_optimization(self):
        raw = scene([((163840, 163840), [point(0, [-160451.421875, -162234.03125, 0])])])
        expected = placement([3388.5720283907563, 1605.9759373578756, 0], 359.8)
        self.assertEqual(verify_point_lbh(raw, [expected])['instances_verified'], 1)
        for changed in (
            placement(expected['native_position'], 0.3),
            placement([3389.5720283907563, 1605.9759373578756, 0], 359.8),
            {**expected, 'scale': 1.01},
        ):
            with self.assertRaisesRegex(ValueError, 'differs from declaration'):
                verify_point_lbh(raw, [changed])

    def test_group_copies_at_a_cell_corner_are_verified(self):
        raw = scene([((0, 0), [point(0, [5, 5, 0], group=True)]),
                     ((10, 10), [point(0, [-5, -5, 0], group=True)])], [[point(0, [0, 0, 0], 90)]])
        report = verify_point_lbh(raw, [placement([5, 5, 0], 90)])
        self.assertEqual(report['spatial_cell_duplicates'], 1)

    def test_copies_away_from_boundary_or_repeated_in_one_cell_are_rejected(self):
        raw = scene([((0, 0), [point(0, [4, 5, 0])]), ((10, 10), [point(0, [-6, -5, 0])])])
        with self.assertRaisesRegex(ValueError, 'away from a cell boundary'):
            verify_point_lbh(raw, [placement([4, 5, 0])])
        raw = scene([((0, 0), [point(0, [5, 5, 0]), point(0, [5, 5, 0])])])
        with self.assertRaisesRegex(ValueError, 'undeclared duplicate'):
            verify_point_lbh(raw, [placement([5, 5, 0])])
        self.assertEqual(verify_point_lbh(raw, [placement([5, 5, 0])] * 2)['instances_verified'], 2)


if __name__ == '__main__':
    unittest.main()
