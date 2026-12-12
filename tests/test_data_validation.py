import unittest
from pathlib import Path

from app.services.data_validation import validate_data
from app.services.geo_loader import load_geo_data
from app.services.rainfall_loader import load_rainfall_workbook


ROOT = Path(__file__).resolve().parents[1]
WORKBOOK = ROOT / "data" / "raw" / "Complete_RJ_Districtwise_rainfall_1951-2025 (1).xlsx"
SHAPEFILE = ROOT / "data" / "geo" / "Final_RJ_411_Districts_GCS.shp" / "Final_RJ_41_Districts_GCS.shp"
CROSSWALK = ROOT / "data" / "reference" / "district_name_crosswalk.csv"


class DataValidationTests(unittest.TestCase):
    def test_actual_sources_pass_phase_two_validations(self):
        rainfall = load_rainfall_workbook(WORKBOOK)
        geo = load_geo_data(SHAPEFILE, CROSSWALK)
        report = validate_data(rainfall, geo, str(CROSSWALK))
        self.assertEqual(41, report.excel_district_count)
        self.assertEqual(41, report.gis_feature_count)
        self.assertEqual("1951-01-01", report.date_minimum)
        self.assertEqual("2025-12-31", report.date_maximum)
        self.assertEqual(0, report.invalid_date_count)
        self.assertEqual(0, report.missing_rainfall_value_count)
        self.assertEqual((), report.duplicate_dates)
        self.assertEqual((), report.duplicate_standardized_excel_names)
        self.assertEqual((), report.duplicate_standardized_gis_names)
        self.assertTrue(report.standardized_sets_match)
        self.assertEqual((), report.invalid_geometry_feature_ids)
        self.assertTrue(report.crs_available)
        self.assertEqual((), report.unexpected_excel_columns)


if __name__ == "__main__":
    unittest.main()
