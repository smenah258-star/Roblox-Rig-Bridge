from __future__ import annotations

import unittest
from unittest.mock import patch

from blender_extension.geometry import geometry_for_part, geometry_source


def bounds(vertices: list[list[float]]) -> tuple[list[float], list[float]]:
    return (
        [min(vertex[axis] for vertex in vertices) for axis in range(3)],
        [max(vertex[axis] for vertex in vertices) for axis in range(3)],
    )


class GeometryTests(unittest.TestCase):
    def test_closed_solids_have_outward_faces(self):
        for shape in ("Block", "Ball", "Cylinder", "Torso", "Wedge", "CornerWedge"):
            with self.subTest(shape=shape):
                vertices, faces, _, _ = geometry_for_part({"shape": shape, "size": [3, 4, 5]})
                center = [sum(axis) / len(vertices) for axis in zip(*vertices)]
                edges = set()
                for face in faces:
                    p, q, r = [vertices[index] for index in face[:3]]
                    a, b = [[x - y for x, y in zip(v, p)] for v in (q, r)]
                    normal = [a[i-2]*b[i-1] - a[i-1]*b[i-2] for i in range(3)]
                    self.assertGreater(sum((p[i]-center[i]) * normal[i] for i in range(3)), 0)
                    for edge in zip(face, face[1:] + face[:1]):
                        self.assertNotIn(edge, edges)
                        edges.add(edge)
                self.assertEqual(edges, {(b, a) for a, b in edges})

    def test_corner_wedge_has_one_high_corner_and_works_as_a_part(self):
        expected = geometry_for_part({"class_name": "CornerWedgePart", "size": [2, 4, 6]})
        self.assertEqual(expected, geometry_for_part({"class_name": "Part", "size": [2, 4, 6],
                                                       "shape": "CornerWedge"}))
        vertices, faces, _, _ = expected
        self.assertEqual([v for v in vertices if v[1] > 0], [[1, 2, -3]])
        self.assertEqual(len(faces), 6)

    def test_file_mesh_proxy_uses_host_bounds_without_scaling_twice(self):
        part = {"class_name": "Part", "size": [2, 4, 6],
                "visual": {"mesh_type": "FileMesh", "scale": [8, 6, 7], "offset": [5, 7, 2]}}
        self.assertEqual(geometry_source(part), "bounds")
        self.assertEqual(bounds(geometry_for_part(part)[0]), ([-1, -2, -3], [1, 2, 3]))

    def test_ball_uses_smooth_rounded_geometry(self) -> None:
        vertices, faces, uvs, smooth = geometry_for_part(
            {
                "size": [2.0, 4.0, 6.0],
                "shape": "Ball",
                "class_name": "Part",
            }
        )

        minimum, maximum = bounds(vertices)
        self.assertGreater(len(vertices), 8)
        self.assertGreater(len(faces), 12)
        self.assertEqual(uvs, None)
        self.assertTrue(smooth)
        for actual, expected in zip(minimum, [-1.0, -2.0, -3.0]):
            self.assertAlmostEqual(actual, expected)
        for actual, expected in zip(maximum, [1.0, 2.0, 3.0]):
            self.assertAlmostEqual(actual, expected)

    def test_roblox_cylinder_axis_is_local_x(self) -> None:
        vertices, _, _, smooth = geometry_for_part(
            {
                "size": [6.0, 2.0, 4.0],
                "shape": "Cylinder",
                "class_name": "Part",
            }
        )

        minimum, maximum = bounds(vertices)
        self.assertTrue(smooth)
        for actual, expected in zip(minimum, [-3.0, -1.0, -2.0]):
            self.assertAlmostEqual(actual, expected)
        for actual, expected in zip(maximum, [3.0, 1.0, 2.0]):
            self.assertAlmostEqual(actual, expected)

    @patch("blender_extension.geometry.standard_head_mesh", return_value=None)
    def test_classic_head_fallback_uses_uniform_size_then_mesh_scale(self, _native) -> None:
        vertices, _, _, smooth = geometry_for_part(
            {
                "size": [2.0, 4.0, 6.0],
                "class_name": "Part",
                "visual": {
                    "kind": "special_mesh",
                    "mesh_type": "Head",
                    "scale": [2.0, 0.5, 1.0],
                    "offset": [1.0, 2.0, 3.0],
                },
            }
        )

        minimum, maximum = bounds(vertices)
        self.assertTrue(smooth)
        for actual, expected in zip(minimum, [-1.4, 1.4, 1.8]):
            self.assertAlmostEqual(actual, expected)
        for actual, expected in zip(maximum, [3.4, 2.6, 4.2]):
            self.assertAlmostEqual(actual, expected)
        self.assertGreater(sum(abs(vertex[1] - 2.6) < 1e-6 for vertex in vertices), 8)

    def test_exact_editable_mesh_geometry_has_priority(self) -> None:
        exact_vertices = [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]]
        exact_faces = [[0, 1, 2]]
        result = geometry_for_part(
            {
                "size": [100.0, 100.0, 100.0],
                "class_name": "MeshPart",
                "visual": {
                    "kind": "mesh_part",
                    "mesh_type": "FileMesh",
                    "scale": [1.0, 1.0, 1.0],
                    "offset": [0.0, 0.0, 0.0],
                },
                "geometry": {
                    "vertices": exact_vertices,
                    "faces": exact_faces,
                    "smooth": True,
                },
            }
        )

        self.assertEqual(result, (exact_vertices, exact_faces, None, True))

    def test_unreadable_meshpart_uses_honest_bounds_proxy(self) -> None:
        vertices, faces, _, smooth = geometry_for_part(
            {
                "size": [2.0, 1.0, 1.0],
                "class_name": "MeshPart",
                "visual": {
                    "kind": "mesh_part",
                    "mesh_type": "FileMesh",
                    "scale": [1.0, 1.0, 1.0],
                    "offset": [0.0, 0.0, 0.0],
                },
            }
        )

        self.assertFalse(smooth)
        self.assertEqual(len(vertices), 8)
        self.assertEqual(len(faces), 12)
        minimum, maximum = bounds(vertices)
        for actual, expected in zip(minimum, [-1.0, -0.5, -0.5]):
            self.assertAlmostEqual(actual, expected)
        for actual, expected in zip(maximum, [1.0, 0.5, 0.5]):
            self.assertAlmostEqual(actual, expected)


if __name__ == "__main__":
    unittest.main()
