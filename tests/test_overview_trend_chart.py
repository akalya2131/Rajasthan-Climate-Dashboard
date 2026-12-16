import json
from pathlib import Path
import shutil
import tempfile
import unittest

import numpy as np
import pandas as pd

from app import create_app
from app.services.dynamic_rainfall_service import (
    calculate_dynamic_rainfall_indices,
    load_daily_rainfall_dataset,
)
from app.services.geo_loader import load_crosswalk


ROOT = Path(__file__).resolve().parents[1]


class OverviewTrendChartTests(unittest.TestCase):
    def test_overview_page_includes_hidden_trend_chart_and_plotly(self):
        app = create_app({"TESTING": True})
        response = app.test_client().get("/")
        self.assertEqual(200, response.status_code)
        html = response.data.decode("utf-8")
        self.assertIn('id="trend-card"', html)
        self.assertIn("hidden", html.split('id="trend-card"')[1].split(">")[0])
        self.assertIn('id="district-trend-chart"', html)
        self.assertIn('id="trend-empty"', html)
        self.assertIn("plotly", html.lower())

    def test_district_selection_index_change_and_year_range_return_expected_series(self):
        load_daily_rainfall_dataset.cache_clear()
        dataset = load_daily_rainfall_dataset(str(ROOT))
        app = create_app({"TESTING": True})
        client = app.test_client()

        # 1. All Rajasthan does not return a district time series.
        all_resp = client.get("/api/rainfall-indices?index=PRCP&start_year=1951&end_year=2025")
        self.assertEqual(200, all_resp.status_code)
        all_payload = all_resp.get_json()
        self.assertIsNone(all_payload["district"])
        self.assertIsNone(all_payload["time_series"])

        # 2. Explicit All Rajasthan value also returns no district time series.
        explicit_all = client.get("/api/rainfall-indices?index=PRCP&start_year=1951&end_year=2025&district=All%20Rajasthan")
        self.assertEqual(200, explicit_all.status_code)
        self.assertIsNone(explicit_all.get_json()["time_series"])

        # 3. Selecting a district returns its dynamically calculated annual series.
        prcp_resp = client.get("/api/rainfall-indices?index=PRCP&start_year=1960&end_year=1964&district=Ajmer")
        self.assertEqual(200, prcp_resp.status_code)
        prcp_payload = prcp_resp.get_json()
        self.assertEqual("Ajmer", prcp_payload["district"])
        self.assertEqual([1960, 1961, 1962, 1963, 1964], [pt["year"] for pt in prcp_payload["time_series"]])
        expected_prcp = calculate_dynamic_rainfall_indices(dataset, "PRCP", 1960, 1964, district="Ajmer")["time_series"]
        self.assertEqual(expected_prcp, prcp_payload["time_series"])

        # 4. Changing index updates the annual series.
        rx1_resp = client.get("/api/rainfall-indices?index=Rx1day&start_year=1960&end_year=1964&district=Ajmer")
        self.assertEqual(200, rx1_resp.status_code)
        rx1_payload = rx1_resp.get_json()
        self.assertEqual("Rx1day", rx1_payload["index"])
        expected_rx1 = calculate_dynamic_rainfall_indices(dataset, "Rx1day", 1960, 1964, district="Ajmer")["time_series"]
        self.assertEqual(expected_rx1, rx1_payload["time_series"])
        self.assertNotEqual(prcp_payload["time_series"], rx1_payload["time_series"])

        # 5. Changing year range updates the annual series.
        range_resp = client.get("/api/rainfall-indices?index=Rx1day&start_year=1970&end_year=1972&district=Ajmer")
        self.assertEqual(200, range_resp.status_code)
        range_payload = range_resp.get_json()
        self.assertEqual([1970, 1971, 1972], [pt["year"] for pt in range_payload["time_series"]])

    def test_missing_and_all_missing_district_series_preserve_nulls(self):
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
            # Ajmer has wet days (8.0) in 1951 and 1953, and 0 wet days in 1952 -> SDII=None in 1952.
            frame.loc[frame["Date"] == pd.Timestamp("1951-01-01"), "Ajmer"] = 8.0
            frame.loc[frame["Date"] == pd.Timestamp("1953-01-01"), "Ajmer"] = 8.0
            # Barmer stays 0.0 across 1951-1975 -> SDII=None for all years.

            wb_path = tmp_root / "data" / "raw" / "Complete_RJ_Districtwise_rainfall_1951-2025 (1).xlsx"
            frame.to_excel(wb_path, index=False, engine="openpyxl")

            load_daily_rainfall_dataset.cache_clear()
            app = create_app({"TESTING": True, "PROJECT_ROOT": tmp_root})
            client = app.test_client()

            partial_resp = client.get("/api/rainfall-indices?index=SDII&start_year=1951&end_year=1953&district=Ajmer")
            self.assertEqual(200, partial_resp.status_code)
            partial_payload = json.loads(partial_resp.data.decode("utf-8"))
            self.assertEqual(
                [{"year": 1951, "value": 8.0}, {"year": 1952, "value": None}, {"year": 1953, "value": 8.0}],
                partial_payload["time_series"],
            )

            all_missing_resp = client.get("/api/rainfall-indices?index=SDII&start_year=1951&end_year=1953&district=Barmer")
            self.assertEqual(200, all_missing_resp.status_code)
            all_missing_payload = json.loads(all_missing_resp.data.decode("utf-8"))
            self.assertIsNone(all_missing_payload["values"]["Barmer"])
            self.assertEqual(0, all_missing_payload["valid_counts"]["Barmer"])
            self.assertEqual(
                [{"year": 1951, "value": None}, {"year": 1952, "value": None}, {"year": 1953, "value": None}],
                all_missing_payload["time_series"],
            )

    def test_frontend_script_handles_gaps_empty_series_and_hiding(self):
        source = (ROOT / "app" / "static" / "js" / "overview_map.js").read_text(encoding="utf-8")
        for expected in (
            "renderTrendChart(payload)",
            "hideTrendChart()",
            "connectgaps: false",
            "Plotly.react",
            "Plotly.purge",
            "displayModeBar: true",
            "displaylogo: false",
            "modeBarButtonsToRemove",
            '"pan2d"',
            '"resetScale2d"',
            '"zoom2d"',
            '"autoScale2d"',
            '"select2d"',
            '"lasso2d"',
            "validCount === 0",
            "Missing values are not replaced with zero.",
            'title: { text: "Year" }',
            "const yAxisTitle = unit ? `${indexCode} (${unit})` : `${indexCode} value`;",
            "title: { text: yAxisTitle }",
            "${district} — ${indexCode} (${period})",
            "formatYearCoverage",
            "of ${totalYears} years",
            "numeric.toFixed(1)",
            "numeric.toFixed(2)",
            "Number.isFinite(numeric)",
            "%{y:.1f}",
            "%{y:.2f}",
            "%{y:.0f}",
            "resetFilters()",
            'categoryFilter.value = "precipitation"',
            'setYearOptions(timePeriodFilter ? timePeriodFilter.value : "historical")',
            'indexFilter.value = "PRCP"',
            'regionFilter.value = ""',
            '"Average"',
            "reset-filters-btn",
            "time-period-filter",
            "updateReferenceBaseline",
            "reference-baseline-note",
            "function setDrawerOpen(isOpen)",
            "filterSidebar.inert = !isOpen",
            "sidebarBackdrop.hidden = !isOpen",
            'event.key === "Escape"',
        ):
            self.assertIn(expected, source)
        self.assertNotIn("Arithmetic mean", source)
        self.assertNotIn("Arithmetic Mean", source)
        self.assertNotIn("displayModeBar: false", source)
        self.assertNotIn("fixedrange: true", source)
        self.assertNotIn('"zoomIn2d"', source)
        self.assertNotIn('"zoomOut2d"', source)
        self.assertNotIn('"toImage"', source)
        self.assertNotIn("valid years)", source)
        self.assertNotIn("All Rajasthan", source)
        self.assertNotIn("Source GIS district name:", source)
        self.assertNotIn("Valid observations:", source)
        self.assertNotIn("arithmetic mean of annual values across", source)
        self.assertNotIn("MATLAB thresholds use mm", source)


if __name__ == "__main__":
    unittest.main()
