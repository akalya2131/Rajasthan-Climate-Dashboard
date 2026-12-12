import unittest
from pathlib import Path

from app.services.dashboard_data import load_dashboard_data


ROOT = Path(__file__).resolve().parents[1]


class DashboardDataTests(unittest.TestCase):
    def test_cached_dashboard_data_uses_real_geojson_and_coverage(self):
        load_dashboard_data.cache_clear()
        dashboard = load_dashboard_data(str(ROOT))
        self.assertEqual("1951-01-01", dashboard.coverage_start)
        self.assertEqual("2025-12-31", dashboard.coverage_end)
        self.assertEqual(tuple(range(1951, 2026)), dashboard.years)
        self.assertEqual(41, dashboard.district_count)
        self.assertEqual(41, len(dashboard.geojson["features"]))
        self.assertEqual(41, len(dashboard.district_names))
        self.assertEqual(41, len({feature["properties"]["district_name"] for feature in dashboard.geojson["features"]}))
        banswara = next(feature for feature in dashboard.geojson["features"] if feature["properties"]["district_name"] == "Banswara")
        self.assertEqual("Banswara\r\nBanswara\r\nBanswara\r\nBanswara", banswara["properties"]["original_gis_name"])
        self.assertTrue(banswara["geometry"]["coordinates"])


if __name__ == "__main__":
    unittest.main()
