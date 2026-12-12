import unittest
from pathlib import Path

from app.services.rainfall_loader import load_rainfall_workbook


ROOT = Path(__file__).resolve().parents[1]
WORKBOOK = ROOT / "data" / "raw" / "Complete_RJ_Districtwise_rainfall_1951-2025 (1).xlsx"


class RainfallLoaderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = load_rainfall_workbook(WORKBOOK)

    def test_loads_original_daily_rows_and_district_columns(self):
        self.assertEqual(27394, len(self.data.records))
        self.assertEqual(41, len(self.data.district_columns))
        self.assertIn("Jodhpur ", self.data.district_columns)

    def test_parses_complete_date_range_without_dropping_records(self):
        self.assertEqual(0, len(self.data.invalid_dates))
        self.assertEqual("1951-01-01", self.data.records[0].date.date().isoformat())
        self.assertEqual("2025-12-31", self.data.records[-1].date.date().isoformat())

    def test_preserves_values_and_reports_no_missing_cells(self):
        self.assertEqual(0, sum(self.data.missing_values_by_district.values()))
        self.assertIsNotNone(self.data.records[0].rainfall_values["Balotra"])
        self.assertEqual((), self.data.unexpected_columns)


if __name__ == "__main__":
    unittest.main()
