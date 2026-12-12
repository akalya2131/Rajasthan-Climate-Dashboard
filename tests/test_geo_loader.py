import unittest
from pathlib import Path

from app.services.geo_loader import load_geo_data


ROOT = Path(__file__).resolve().parents[1]
SHAPEFILE = ROOT / "data" / "geo" / "Final_RJ_411_Districts_GCS.shp" / "Final_RJ_41_Districts_GCS.shp"
CROSSWALK = ROOT / "data" / "reference" / "district_name_crosswalk.csv"


class GeoLoaderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = load_geo_data(SHAPEFILE, CROSSWALK)

    def test_loads_all_features_with_original_crs(self):
        self.assertEqual(41, len(self.data.features))
        self.assertIn("GCS_WGS_1984", self.data.crs_wkt)

    def test_applies_only_approved_banswara_crosswalk_in_memory(self):
        banswara = next(feature for feature in self.data.features if feature.standardized_district_name == "Banswara")
        self.assertEqual("Banswara\r\nBanswara\r\nBanswara\r\nBanswara", banswara.original_district_name)
        self.assertEqual("Banswara", banswara.standardized_district_name)
        self.assertEqual(3, banswara.feature_id)

    def test_all_geometries_pass_structural_validity_checks(self):
        self.assertTrue(all(feature.is_structurally_valid for feature in self.data.features))


if __name__ == "__main__":
    unittest.main()
