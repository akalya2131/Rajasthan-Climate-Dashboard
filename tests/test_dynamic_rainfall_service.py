import csv
import io
import os
from pathlib import Path
import shutil

import pandas as pd
import pytest

from app import create_app
from app.services.dashboard_data import load_dashboard_data
from app.services.dynamic_rainfall_service import (
    calculate_dynamic_rainfall_indices,
    load_daily_rainfall_dataset,
    load_daily_rainfall_from_paths,
)
from app.services.geo_loader import load_crosswalk
from app.services.rainfall_indices import INDEX_NAMES


ROOT = Path(__file__).resolve().parents[1]
RAW_WORKBOOK = ROOT / "data" / "raw" / "Complete_RJ_Districtwise_rainfall_1951-2025 (1).xlsx"
PROCESSED_WORKBOOK = ROOT / "data" / "processed" / "Rajasthan_Rainfall_Indices_1951_2025.xlsx"
CROSSWALK = ROOT / "data" / "reference" / "district_name_crosswalk.csv"
SHAPEFILE_DIR = ROOT / "data" / "geo" / "Final_RJ_411_Districts_GCS.shp"


def _setup_temp_reference_project(tmp_path: Path, end_date: str = "1975-12-31", mutator=None) -> Path:
    (tmp_path / "data" / "raw").mkdir(parents=True, exist_ok=True)
    (tmp_path / "data" / "reference").mkdir(parents=True, exist_ok=True)
    shutil.copytree(SHAPEFILE_DIR, tmp_path / "data" / "geo" / "Final_RJ_411_Districts_GCS.shp", dirs_exist_ok=True)
    cw_dst = tmp_path / "data" / "reference" / "district_name_crosswalk.csv"
    shutil.copy2(CROSSWALK, cw_dst)

    excel_cols = [row["excel_original_name"] for row in load_crosswalk(cw_dst)]
    dates = pd.date_range("1951-01-01", end_date, freq="D")
    frame = pd.DataFrame({"Date": dates})
    for col in excel_cols:
        frame[col] = 0.0

    if mutator is not None:
        mutator(frame)

    wb_path = tmp_path / "data" / "raw" / "Complete_RJ_Districtwise_rainfall_1951-2025 (1).xlsx"
    frame.to_excel(wb_path, index=False, engine="openpyxl")
    return tmp_path


def test_real_raw_workbook_loads_dynamically_for_1951_2025():
    assert RAW_WORKBOOK.exists()
    assert PROCESSED_WORKBOOK.exists()
    load_daily_rainfall_dataset.cache_clear()
    dataset = load_daily_rainfall_dataset(str(ROOT))

    assert dataset.years == tuple(range(1951, 2026))
    assert len(dataset.years) == 75
    assert len(dataset.districts) == 41
    assert "Jodhpur" in dataset.districts
    assert "Jodhpur " not in dataset.districts

    for index_code in INDEX_NAMES:
        res = calculate_dynamic_rainfall_indices(dataset, index_code, 1951, 2025, district="Ajmer")
        assert res["source"] == "daily_rainfall_workbook"
        assert res["total_dataset_years"] == 75
        assert res["selected_years"] == 75
        assert res["reference_period"] == "1951-1975"
        assert len(res["districts"]) == 41
        assert len(res["time_series"]) == 75


def test_cache_hits_and_reloads_when_source_workbook_changes(tmp_path):
    load_daily_rainfall_dataset.cache_clear()
    first_real = load_daily_rainfall_dataset(str(ROOT))
    second_real = load_daily_rainfall_dataset(str(ROOT))
    assert first_real is second_real
    assert load_daily_rainfall_dataset.cache_info().hits >= 1

    proj = _setup_temp_reference_project(tmp_path, "1975-12-31")
    load_daily_rainfall_dataset.cache_clear()
    load_dashboard_data.cache_clear()

    first_ds = load_daily_rainfall_dataset(str(proj))
    first_dash = load_dashboard_data(str(proj))
    assert first_ds.years == tuple(range(1951, 1976))
    assert first_dash.years == tuple(range(1951, 1976))

    # Update workbook within 1951-1975 and advance mtime to verify automatic cache invalidation.
    wb_path = proj / "data" / "raw" / "Complete_RJ_Districtwise_rainfall_1951-2025 (1).xlsx"
    excel_cols = [row["excel_original_name"] for row in load_crosswalk(CROSSWALK)]
    dates = pd.date_range("1951-01-01", "1975-12-31", freq="D")
    updated = pd.DataFrame({"Date": dates, **{col: 0.0 for col in excel_cols}})
    updated.loc[0, "Ajmer"] = 25.0
    updated.to_excel(wb_path, index=False, engine="openpyxl")
    stat = wb_path.stat()
    os.utime(wb_path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000_000))

    second_ds = load_daily_rainfall_dataset(str(proj))
    second_dash = load_dashboard_data(str(proj))
    assert second_ds is not first_ds
    assert second_dash is not first_dash
    res = calculate_dynamic_rainfall_indices(second_ds, "PRCP", 1951, 1951, district="Ajmer")
    assert res["values"]["Ajmer"] == pytest.approx(25.0)


def test_rejects_missing_reference_period_incomplete_year_and_negative_values(tmp_path):
    # Missing 1951-1975 reference period
    bad_wb = tmp_path / "no_ref.xlsx"
    excel_cols = [row["excel_original_name"] for row in load_crosswalk(CROSSWALK)]
    dates = pd.date_range("1980-01-01", "1981-12-31", freq="D")
    frame = pd.DataFrame({"Date": dates, **{col: 0.0 for col in excel_cols}})
    frame.to_excel(bad_wb, index=False, engine="openpyxl")
    with pytest.raises(ValueError, match="1951-1975"):
        load_daily_rainfall_from_paths(bad_wb, CROSSWALK)

    # Incomplete calendar year
    proj_partial = _setup_temp_reference_project(tmp_path / "partial", "1951-06-30")
    wb_partial = proj_partial / "data" / "raw" / "Complete_RJ_Districtwise_rainfall_1951-2025 (1).xlsx"
    cw_partial = proj_partial / "data" / "reference" / "district_name_crosswalk.csv"
    with pytest.raises(ValueError, match="Complete calendar-year observations"):
        load_daily_rainfall_from_paths(wb_partial, cw_partial)

    # Negative rainfall value
    proj_neg = _setup_temp_reference_project(
        tmp_path / "neg",
        "1975-12-31",
        mutator=lambda df: df.__setitem__("Ajmer", df["Ajmer"].where(df["Date"] != pd.Timestamp("1951-05-01"), -1.0)),
    )
    wb_neg = proj_neg / "data" / "raw" / "Complete_RJ_Districtwise_rainfall_1951-2025 (1).xlsx"
    cw_neg = proj_neg / "data" / "reference" / "district_name_crosswalk.csv"
    with pytest.raises(ValueError, match="negative rainfall"):
        load_daily_rainfall_from_paths(wb_neg, cw_neg)


def test_real_dataset_api_chart_and_csv_export_end_to_end():
    load_daily_rainfall_dataset.cache_clear()
    load_dashboard_data.cache_clear()
    app = create_app({"TESTING": True})
    client = app.test_client()

    page = client.get("/")
    assert page.status_code == 200
    html = page.data.decode("utf-8")
    assert "75 of 75 years" in html
    assert '<option value="2025" selected>2025</option>' in html
    assert "reset-filters-btn" in html
    assert "export-csv-btn" in html

    # All-district dynamic API query (2001-2005)
    all_resp = client.get("/api/rainfall-indices?index=CWD&start_year=2001&end_year=2005")
    assert all_resp.status_code == 200
    all_json = all_resp.get_json()
    assert all_json["selected_years"] == 5
    assert all_json["total_dataset_years"] == 75
    assert len(all_json["districts"]) == 41
    assert all_json["time_series"] is None

    # Selected-district dynamic API query (2001-2005)
    dist_resp = client.get("/api/rainfall-indices?index=PRCP&start_year=2001&end_year=2005&district=Ajmer")
    assert dist_resp.status_code == 200
    dist_json = dist_resp.get_json()
    assert dist_json["district"] == "Ajmer"
    assert [pt["year"] for pt in dist_json["time_series"]] == [2001, 2002, 2003, 2004, 2005]
    assert dist_json["values"]["Ajmer"] == pytest.approx(
        sum(pt["value"] for pt in dist_json["time_series"]) / 5
    )

    # Dynamic CSV exports (all-Rajasthan and selected district)
    export_all = client.get("/api/rainfall-indices/export?index=PRCP&start_year=2001&end_year=2005")
    assert export_all.status_code == 200
    all_rows = list(csv.reader(io.StringIO(export_all.data.decode("utf-8"))))
    assert len(all_rows) == 42  # header + 41 districts

    export_dist = client.get("/api/rainfall-indices/export?index=PRCP&start_year=2001&end_year=2005&district=Ajmer")
    assert export_dist.status_code == 200
    dist_rows = list(csv.reader(io.StringIO(export_dist.data.decode("utf-8"))))
    assert len(dist_rows) == 6   # header + 5 years (2001-2005)
