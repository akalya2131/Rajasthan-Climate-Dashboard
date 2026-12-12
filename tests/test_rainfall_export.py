import csv
import io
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


class RainfallExportTests(unittest.TestCase):
    def test_all_rajasthan_csv_export_contains_41_districts_and_headers(self):
        load_daily_rainfall_dataset.cache_clear()
        dataset = load_daily_rainfall_dataset(str(ROOT))
        app = create_app({"TESTING": True})

        response = app.test_client().get("/api/rainfall-indices/export?index=PRCP&start_year=1951&end_year=1955")
        self.assertEqual(200, response.status_code)
        self.assertTrue(response.content_type.startswith("text/csv"))
        self.assertEqual(
            'attachment; filename="rajasthan_PRCP_all_districts_1951_1955.csv"',
            response.headers.get("Content-Disposition"),
        )
        self.assertEqual("no-store", response.headers.get("Cache-Control"))

        rows = list(csv.reader(io.StringIO(response.data.decode("utf-8"))))
        self.assertEqual(
            ["District", "Index", "Start_Year", "End_Year", "Aggregated_Value", "Valid_Observation_Count"],
            rows[0],
        )
        data_rows = rows[1:]
        self.assertEqual(41, len(data_rows))
        self.assertEqual(list(dataset.districts), [row[0] for row in data_rows])

        ajmer_row = next(row for row in data_rows if row[0] == "Ajmer")
        expected = calculate_dynamic_rainfall_indices(dataset, "PRCP", 1951, 1955)
        self.assertEqual("PRCP", ajmer_row[1])
        self.assertEqual("1951", ajmer_row[2])
        self.assertEqual("1955", ajmer_row[3])
        self.assertEqual(f"{float(expected['values']['Ajmer']):.1f}", ajmer_row[4])
        self.assertEqual("5", ajmer_row[5])

    def test_individual_district_csv_export_respects_index_and_year_range(self):
        load_daily_rainfall_dataset.cache_clear()
        dataset = load_daily_rainfall_dataset(str(ROOT))
        app = create_app({"TESTING": True})

        response = app.test_client().get(
            "/api/rainfall-indices/export?index=Rx1day&start_year=1960&end_year=1962&district=Sawai%20Madhopur"
        )
        self.assertEqual(200, response.status_code)
        self.assertEqual(
            'attachment; filename="rajasthan_Rx1day_sawai_madhopur_1960_1962.csv"',
            response.headers.get("Content-Disposition"),
        )

        rows = list(csv.reader(io.StringIO(response.data.decode("utf-8"))))
        self.assertEqual(["Year", "District", "Index", "Value"], rows[0])
        self.assertEqual(3, len(rows[1:]))
        expected_series = calculate_dynamic_rainfall_indices(
            dataset, "Rx1day", 1960, 1962, district="Sawai Madhopur"
        )["time_series"]
        for idx, item in enumerate(expected_series, start=1):
            self.assertEqual(str(item["year"]), rows[idx][0])
            self.assertEqual("Sawai Madhopur", rows[idx][1])
            self.assertEqual("Rx1day", rows[idx][2])
            self.assertEqual(f"{float(item['value']):.1f}", rows[idx][3])

    def test_single_year_filename_and_missing_values_stay_empty_cells(self):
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
            # Ajmer: 1951 has two 6.5 days (SDII=6.5), 1952 dry (SDII=empty), 1953 has 23.13 (SDII=23.13 -> 23.1 in CSV)
            frame.loc[frame["Date"] == pd.Timestamp("1951-01-01"), "Ajmer"] = 6.5
            frame.loc[frame["Date"] == pd.Timestamp("1951-01-02"), "Ajmer"] = 6.5
            frame.loc[frame["Date"] == pd.Timestamp("1953-01-01"), "Ajmer"] = 23.13
            # Barmer stays 0.0 across 1951-1975 -> SDII empty.

            wb_path = tmp_root / "data" / "raw" / "Complete_RJ_Districtwise_rainfall_1951-2025 (1).xlsx"
            frame.to_excel(wb_path, index=False, engine="openpyxl")

            load_daily_rainfall_dataset.cache_clear()
            app = create_app({"TESTING": True, "PROJECT_ROOT": tmp_root})
            client = app.test_client()

            dist_resp = client.get(
                "/api/rainfall-indices/export?time_period=historical&index=SDII&start_year=1951&end_year=1953&district=Ajmer"
            )
            self.assertEqual(200, dist_resp.status_code)
            dist_rows = list(csv.reader(io.StringIO(dist_resp.data.decode("utf-8"))))
            self.assertEqual(["1951", "Ajmer", "SDII", "6.5"], dist_rows[1])
            self.assertEqual(["1952", "Ajmer", "SDII", ""], dist_rows[2])
            self.assertEqual(["1953", "Ajmer", "SDII", "23.1"], dist_rows[3])

            # All Rajasthan average keeps full precision in API JSON and 1 decimal in CSV
            api_avg = client.get("/api/rainfall-indices?index=SDII&start_year=1951&end_year=1953").get_json()
            self.assertAlmostEqual((6.5 + 23.13) / 2, api_avg["values"]["Ajmer"])
            all_avg_resp = client.get(
                "/api/rainfall-indices/export?index=SDII&start_year=1951&end_year=1953"
            )
            all_avg_rows = list(csv.reader(io.StringIO(all_avg_resp.data.decode("utf-8"))))
            ajmer_avg_row = next(row for row in all_avg_rows[1:] if row[0] == "Ajmer")
            self.assertEqual("14.8", ajmer_avg_row[4])

            # All Rajasthan single-year with Barmer missing
            all_resp = client.get(
                "/api/rainfall-indices/export?index=SDII&start_year=1952&end_year=1952"
            )
            self.assertEqual(200, all_resp.status_code)
            self.assertEqual(
                'attachment; filename="rajasthan_SDII_all_districts_1952.csv"',
                all_resp.headers.get("Content-Disposition"),
            )
            all_rows = list(csv.reader(io.StringIO(all_resp.data.decode("utf-8"))))
            barmer_row = next(row for row in all_rows[1:] if row[0] == "Barmer")
            self.assertEqual(["Barmer", "SDII", "1952", "1952", "", "0"], barmer_row)

    def test_csv_export_rejects_invalid_parameters_and_missing_workbook(self):
        load_daily_rainfall_dataset.cache_clear()
        app = create_app({"TESTING": True})
        client = app.test_client()

        for query in (
            "/api/rainfall-indices/export?index=TEMP",
            "/api/rainfall-indices/export?index=PRCP&start_year=1950&end_year=2025",
            "/api/rainfall-indices/export?index=PRCP&start_year=1951&end_year=2026",
            "/api/rainfall-indices/export?index=PRCP&start_year=2000&end_year=1990",
            "/api/rainfall-indices/export?index=PRCP&start_year=bad&end_year=2025",
            "/api/rainfall-indices/export?index=PRCP&district=InvalidDistrict",
            "/api/rainfall-indices/export?time_period=future&index=PRCP",
        ):
            response = client.get(query)
            self.assertEqual(400, response.status_code, msg=query)
            self.assertIn("error", response.get_json())

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_root = Path(tmpdir)
            load_daily_rainfall_dataset.cache_clear()
            missing_app = create_app({"TESTING": True, "PROJECT_ROOT": tmp_root})
            missing_resp = missing_app.test_client().get("/api/rainfall-indices/export?index=PRCP")
            self.assertEqual(500, missing_resp.status_code)
            self.assertIn("error", missing_resp.get_json())

    def test_dashboard_renders_export_button_and_js_updates_href(self):
        app = create_app({"TESTING": True})
        response = app.test_client().get("/")
        self.assertEqual(200, response.status_code)
        html = response.data.decode("utf-8")
        self.assertIn('id="export-csv-btn"', html)
        self.assertIn("Download CSV", html)
        self.assertIn("/api/rainfall-indices/export", html)

        js_source = (ROOT / "app" / "static" / "js" / "overview_map.js").read_text(encoding="utf-8")
        self.assertIn("export-csv-btn", js_source)
        self.assertIn("updateExportHref()", js_source)
        self.assertIn("/api/rainfall-indices/export?", js_source)


if __name__ == "__main__":
    unittest.main()
