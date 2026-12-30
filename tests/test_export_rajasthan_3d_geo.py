import json
from pathlib import Path
import unittest

from scripts.export_rajasthan_3d_geo import (
    DEFAULT_OUTPUT,
    _signed_area,
    build_multipolygon_coordinates,
)


class ExportRajasthan3DGeoTests(unittest.TestCase):
    def test_preserves_holes_and_normalizes_rfc7946_winding(self):
        # Shapefile convention: outer ring CW, hole ring CCW.
        outer_cw = [(0.0, 0.0), (0.0, 10.0), (10.0, 10.0), (10.0, 0.0), (0.0, 0.0)]
        hole_ccw = [(2.0, 2.0), (8.0, 2.0), (8.0, 8.0), (2.0, 8.0), (2.0, 2.0)]

        coords, stats = build_multipolygon_coordinates([outer_cw, hole_ccw], district_name="Test")

        self.assertEqual(1, len(coords))
        self.assertEqual(2, len(coords[0]))
        self.assertEqual(1, stats.outer_part_count)
        self.assertEqual(1, stats.hole_count)
        self.assertEqual(2, stats.total_rings)
        self.assertEqual((), stats.winding_warnings)
        # RFC 7946: outer ring CCW (>0), hole ring CW (<0).
        self.assertGreater(_signed_area([(x, y) for x, y in coords[0][0]]), 0.0)
        self.assertLess(_signed_area([(x, y) for x, y in coords[0][1]]), 0.0)

    def test_preserves_multipart_and_island_inside_hole(self):
        outer_cw = [(0.0, 0.0), (0.0, 20.0), (20.0, 20.0), (20.0, 0.0), (0.0, 0.0)]
        hole_ccw = [(4.0, 4.0), (16.0, 4.0), (16.0, 16.0), (4.0, 16.0), (4.0, 4.0)]
        island_cw = [(8.0, 8.0), (8.0, 12.0), (12.0, 12.0), (12.0, 8.0), (8.0, 8.0)]
        exclave_cw = [(30.0, 0.0), (30.0, 5.0), (35.0, 5.0), (35.0, 0.0), (30.0, 0.0)]

        coords, stats = build_multipolygon_coordinates(
            [outer_cw, hole_ccw, island_cw, exclave_cw],
            district_name="MultipartTest",
        )

        self.assertEqual(3, stats.outer_part_count)
        self.assertEqual(1, stats.hole_count)
        self.assertEqual(4, stats.total_rings)
        self.assertEqual(3, len(coords))

    def test_exported_geojson_matches_41_districts_if_present(self):
        if not DEFAULT_OUTPUT.is_file():
            self.skipTest(f"{DEFAULT_OUTPUT} has not been generated yet.")
        data = json.loads(Path(DEFAULT_OUTPUT).read_text(encoding="utf-8"))
        self.assertEqual("FeatureCollection", data["type"])
        self.assertEqual(41, len(data["features"]))
        names = [feat["properties"]["district_name"] for feat in data["features"]]
        self.assertEqual(41, len(set(names)))
        for feat in data["features"]:
            geom = feat["geometry"]
            self.assertEqual("MultiPolygon", geom["type"])
            self.assertTrue(geom["coordinates"])
            for polygon in geom["coordinates"]:
                self.assertGreater(_signed_area([(x, y) for x, y in polygon[0]]), 0.0)
                for hole in polygon[1:]:
                    self.assertLess(_signed_area([(x, y) for x, y in hole]), 0.0)


if __name__ == "__main__":
    unittest.main()
