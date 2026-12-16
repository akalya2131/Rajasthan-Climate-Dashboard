import json
from pathlib import Path
import re
import shutil
import unittest

import numpy as np
import pandas as pd

from app import create_app
from app.services.dashboard_data import load_dashboard_data
from app.services.dynamic_rainfall_service import (
    calculate_dynamic_rainfall_indices,
    load_daily_rainfall_dataset,
)
from app.services.geo_loader import load_crosswalk


ROOT = Path(__file__).resolve().parents[1]


class OverviewRouteTests(unittest.TestCase):
    def test_overview_shell_renders_leaflet_map_and_actual_coverage(self):
        load_dashboard_data.cache_clear()
        app = create_app({"TESTING": True})
        response = app.test_client().get("/")
        self.assertEqual(200, response.status_code)
        self.assertIn(b"Rajasthan district boundaries", response.data)
        self.assertIn(b"district-map", response.data)
        self.assertIn(b"category-filter", response.data)
        self.assertIn(b"time-period-filter", response.data)
        self.assertIn(b'id="mobile-filters-btn"', response.data)
        self.assertIn(b'aria-controls="filter-sidebar"', response.data)
        self.assertIn(b'id="sidebar-backdrop"', response.data)
        self.assertIn(b'id="close-filters-btn"', response.data)
        self.assertIn(b'id="filter-sidebar" class="filter-sidebar" aria-label="Dashboard filters" aria-hidden="true" inert', response.data)
        rendered = response.data.decode("utf-8")
        self.assertRegex(
            rendered,
            r'<option value="historical" selected>\s*Historical(?: IMD \(1951-2025\))?\s*</option>',
        )
        self.assertRegex(
            rendered,
            r'<option value="ssp245">\s*(?:Future )?SSP2-4\.5(?: \(2026-2100\))?\s*</option>',
        )
        self.assertRegex(
            rendered,
            r'<option value="ssp585">\s*(?:Future )?SSP5-8\.5(?: \(2026-2100\))?\s*</option>',
        )
        self.assertIn(b"index-filter", response.data)
        self.assertIn(b"region-filter", response.data)
        self.assertIn(b"start-year", response.data)
        self.assertIn(b"end-year", response.data)
        self.assertIn(b'<option value="precipitation" selected>Precipitation</option>', response.data)
        self.assertNotIn(b">Rainfall<", response.data)
        self.assertNotIn(b"All Rajasthan", response.data)
        self.assertIn(b"Select a district", response.data)
        self.assertIn(b'id="reset-filters-btn"', response.data)
        self.assertIn(b"Reset Filters", response.data)
        self.assertNotIn(b"Mean rainfall", response.data)
        self.assertNotIn(b"Extreme rainfall", response.data)
        self.assertNotIn(b"Duration-based", response.data)
        self.assertNotIn(b"Frequency-based", response.data)
        self.assertIn(b'value="PRCP"', response.data)
        expected_labels = [
            "RD – Rainy days (days)",
            "PRCP – Annual total rainfall (mm)",
            "SDII – Simple daily intensity index (mm/day)",
            "Rx1day – Maximum 1-day rainfall amount (mm)",
            "Rx3day – Maximum 3-day rainfall amount (mm)",
            "Rx5day – Maximum 5-day rainfall amount (mm)",
            "R95p – Very wet days (mm)",
            "R99p – Extremely wet days (mm)",
            "Rheavy – Heavy rainfall days (days)",
            "Rmod – Moderate rainfall days (days)",
            "Rlight – Light rainfall days (days)",
            "CWD – Consecutive wet days (days)",
            "CDD – Consecutive dry days (days)",
        ]
        html = response.data.decode("utf-8")
        index_select_match = re.search(r'<select id="index-filter"[^>]*>(.*?)</select>', html, re.S)
        self.assertIsNotNone(index_select_match)
        rendered_labels = re.findall(r"<option [^>]*>(.*?)</option>", index_select_match.group(1))
        self.assertEqual(expected_labels, rendered_labels)
        self.assertIn('<option value="PRCP" data-unit="mm" data-label="Annual total rainfall" selected>PRCP – Annual total rainfall (mm)</option>', index_select_match.group(1))
        self.assertIn(b"Banswara", response.data)
        self.assertNotIn(b"Historical coverage", response.data)
        self.assertNotIn(b"41 Rajasthan districts", response.data)
        self.assertIn(b"leaflet", response.data.lower())

    def test_rainfall_indices_api_returns_aggregated_values_and_series(self):
        load_daily_rainfall_dataset.cache_clear()
        app = create_app({"TESTING": True})
        client = app.test_client()

        response = client.get("/api/rainfall-indices?time_period=historical&index=PRCP&start_year=1951&end_year=1955&district=Ajmer")
        self.assertEqual(200, response.status_code)
        payload = response.get_json()
        self.assertEqual("historical", payload["time_period"])
        self.assertEqual("PRCP", payload["index"])
        self.assertEqual("mm", payload["unit"])
        self.assertFalse(payload["unit_confirmed"])
        self.assertEqual("daily_rainfall_workbook", payload["source"])
        self.assertEqual(1951, payload["start_year"])
        self.assertEqual(1955, payload["end_year"])
        self.assertEqual(5, payload["selected_years"])
        self.assertEqual(75, payload["total_dataset_years"])
        self.assertEqual("arithmetic_mean", payload["aggregation"])
        self.assertEqual("Ajmer", payload["district"])
        self.assertEqual(41, len(payload["districts"]))
        self.assertEqual(5, payload["valid_counts"]["Ajmer"])
        self.assertEqual(5, len(payload["time_series"]))
        expected_mean = sum(item["value"] for item in payload["time_series"]) / 5
        self.assertAlmostEqual(expected_mean, payload["values"]["Ajmer"])

    def test_rainfall_indices_api_rejects_invalid_parameters(self):
        load_daily_rainfall_dataset.cache_clear()
        app = create_app({"TESTING": True})
        client = app.test_client()

        for query in (
            "/api/rainfall-indices?index=INVALID",
            "/api/rainfall-indices?index=PRCP&start_year=1950&end_year=2025",
            "/api/rainfall-indices?index=PRCP&start_year=1951&end_year=2026",
            "/api/rainfall-indices?index=PRCP&start_year=2000&end_year=1990",
            "/api/rainfall-indices?index=PRCP&start_year=abc&end_year=2025",
            "/api/rainfall-indices?index=PRCP&district=UnknownDistrict",
            "/api/rainfall-indices?time_period=future&index=PRCP",
        ):
            response = client.get(query)
            self.assertEqual(400, response.status_code, msg=query)
            self.assertIn("error", response.get_json())

    def test_ssp_rainfall_requests_return_scenario_specific_projection_data(self):
        app = create_app({"TESTING": True})
        for scenario in ("ssp245", "ssp585"):
            response = app.test_client().get(
                f"/api/rainfall-indices?time_period={scenario}&index=PRCP&start_year=2026&end_year=2027&district=Ajmer"
            )
            self.assertEqual(200, response.status_code)
            payload = response.get_json()
            self.assertEqual(scenario, payload["time_period"])
            self.assertEqual(scenario, payload["scenario"])
            self.assertEqual("ssp_daily_ensemble_rainfall", payload["source"])
            self.assertEqual("365_day_no_leap", payload["calendar"])
            self.assertEqual("Ajmer", payload["district"])
            self.assertEqual(2, len(payload["time_series"]))

    def test_ssp_temperature_requests_return_scenario_specific_projection_data(self):
        response = create_app({"TESTING": True}).test_client().get(
            "/api/temperature-indices?time_period=ssp245&index=Tmax&start_year=2026&end_year=2100"
        )
        self.assertEqual(200, response.status_code)
        payload = response.get_json()
        self.assertEqual("ssp245", payload["scenario"])
        self.assertEqual("ssp_daily_ensemble_temperature", payload["source"])
        self.assertEqual("2001-2025", payload["reference_period"])
        self.assertEqual("365_day_no_leap", payload["calendar"])

    def test_ssp_temperature_exports_and_filters(self):
        client = create_app({"TESTING": True}).test_client()
        response = client.get(
            "/api/temperature-indices?time_period=ssp585&index=T40D&start_year=2026&end_year=2027&district=Ajmer"
        )
        self.assertEqual(200, response.status_code)
        self.assertEqual(2, len(response.get_json()["time_series"]))
        export = client.get(
            "/api/temperature-indices/export?time_period=ssp585&index=Tmax&start_year=2026&end_year=2027&district=Ajmer"
        )
        self.assertEqual(200, export.status_code)
        self.assertIn("ssp585", export.headers["Content-Disposition"])

    def test_ssp_rainfall_supports_all_indices_and_projection_exports(self):
        client = create_app({"TESTING": True}).test_client()
        for index_code in ("PRCP", "Rx1day", "Rx3day", "Rx5day", "RD", "SDII", "Rheavy", "Rmod", "Rlight", "R95p", "R99p", "CWD", "CDD"):
            response = client.get(
                f"/api/rainfall-indices?time_period=ssp585&index={index_code}&start_year=2026&end_year=2026"
            )
            self.assertEqual(200, response.status_code, msg=index_code)
            self.assertEqual(41, len(response.get_json()["values"]))
        export = client.get(
            "/api/rainfall-indices/export?time_period=ssp245&index=PRCP&start_year=2026&end_year=2027&district=Ajmer"
        )
        self.assertEqual(200, export.status_code)
        self.assertIn("ssp245", export.headers["Content-Disposition"])

    def test_rainfall_indices_api_preserves_null_values_in_json(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_root = Path(tmpdir)
            (tmp_root / "data" / "raw").mkdir(parents=True)
            (tmp_root / "data" / "reference").mkdir(parents=True)
            crosswalk_dst = tmp_root / "data" / "reference" / "district_name_crosswalk.csv"
            shutil.copy2(ROOT / "data" / "reference" / "district_name_crosswalk.csv", crosswalk_dst)

            excel_cols = [row["excel_original_name"] for row in load_crosswalk(crosswalk_dst)]
            dates = pd.date_range("1951-01-01", "1975-12-31", freq="D")
            frame = pd.DataFrame({"Date": dates})
            for col in excel_cols:
                frame[col] = 0.0
            # Jodhpur has 0 wet days in 1951 (SDII -> null) and 1 wet day (4.0) in 1952 (SDII -> 4.0).
            # Barmer stays 0.0 across 1951-1975 (SDII -> null).
            frame.loc[frame["Date"] == pd.Timestamp("1952-01-01"), "Jodhpur "] = 4.0

            wb_path = tmp_root / "data" / "raw" / "Complete_RJ_Districtwise_rainfall_1951-2025 (1).xlsx"
            frame.to_excel(wb_path, index=False, engine="openpyxl")

            load_daily_rainfall_dataset.cache_clear()
            app = create_app({"TESTING": True, "PROJECT_ROOT": tmp_root})
            response = app.test_client().get("/api/rainfall-indices?index=SDII&start_year=1951&end_year=1952&district=Jodhpur")
            self.assertEqual(200, response.status_code)
            raw_text = response.data.decode("utf-8")
            self.assertNotIn("NaN", raw_text)
            payload = json.loads(raw_text)
            self.assertIsNone(payload["values"]["Barmer"])
            self.assertEqual(0, payload["valid_counts"]["Barmer"])
            self.assertAlmostEqual(4.0, payload["values"]["Jodhpur"])
            self.assertEqual(1, payload["valid_counts"]["Jodhpur"])
            self.assertEqual([{"year": 1951, "value": None}, {"year": 1952, "value": 4.0}], payload["time_series"])


if __name__ == "__main__":
    unittest.main()
