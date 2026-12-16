import csv
import io
import json
import os
from pathlib import Path
import re
import shutil

import numpy as np
import pandas as pd
import pytest

from app import create_app
from app.services.dynamic_rainfall_service import load_daily_rainfall_dataset
from app.services.dynamic_temperature_service import (
    calculate_dynamic_temperature_indices,
    load_daily_temperature_dataset,
    load_daily_temperature_from_paths,
)
from app.services.geo_loader import load_crosswalk
from app.services.rainfall_indices import INDEX_NAMES
from app.services.temperature_indices import (
    TEMPERATURE_COUNT_INDICES,
    TEMPERATURE_INDEX_NAMES,
    calculate_single_temperature_index,
)


ROOT = Path(__file__).resolve().parents[1]
RAW_TMIN = ROOT / "data" / "temperature" / "Minimum_Temp_districtwise_1951_2025_Raw.csv"
RAW_TMAX = ROOT / "data" / "temperature" / "Maximum_Temp_districtwise_1951_2025_Raw.csv"
CROSSWALK = ROOT / "data" / "reference" / "district_name_crosswalk.csv"


def _write_synthetic_temp_project(tmp_path: Path, end_date: str = "1976-12-31", mutator=None) -> Path:
    (tmp_path / "data" / "temperature").mkdir(parents=True, exist_ok=True)
    (tmp_path / "data" / "reference").mkdir(parents=True, exist_ok=True)
    cw_dst = tmp_path / "data" / "reference" / "district_name_crosswalk.csv"
    shutil.copy2(CROSSWALK, cw_dst)

    upper_cols = [row["standardized_name"].upper() for row in load_crosswalk(cw_dst)]
    dates = pd.date_range("1951-01-01", end_date, freq="D")
    date_strings = dates.strftime("%d-%b-%Y")

    tmin_df = pd.DataFrame({"Date": date_strings})
    tmax_df = pd.DataFrame({"Date": date_strings})
    for col in upper_cols:
        tmin_df[col] = 15.0
        tmax_df[col] = 30.0

    if mutator is not None:
        mutator(dates, tmin_df, tmax_df)

    tmin_df.to_csv(tmp_path / "data" / "temperature" / "Minimum_Temp_districtwise_1951_2025_Raw.csv", index=False)
    tmax_df.to_csv(tmp_path / "data" / "temperature" / "Maximum_Temp_districtwise_1951_2025_Raw.csv", index=False)
    return tmp_path


def test_real_temperature_csvs_load_align_and_preserve_missing_values():
    assert RAW_TMIN.exists()
    assert RAW_TMAX.exists()
    load_daily_temperature_dataset.cache_clear()
    dataset = load_daily_temperature_dataset(str(ROOT))

    assert dataset.years == tuple(range(1951, 2026))
    assert len(dataset.years) == 75
    assert len(dataset.districts) == 41
    assert set(dataset.districts) == {
        row["standardized_name"]
        for row in load_crosswalk(CROSSWALK)
        if row.get("approval_status", "").strip().lower() == "approved"
    }
    assert dataset.missing_tmin_count == 14
    assert dataset.missing_tmax_count == 0
    assert dataset.reference_start == 1951
    assert dataset.reference_end == 1975
    assert len(dataset.thresholds) == 41

    for index_code in TEMPERATURE_INDEX_NAMES:
        res = calculate_dynamic_temperature_indices(dataset, index_code, 1951, 2025, district="Ajmer")
        assert res["category"] == "temperature"
        assert res["index"] == index_code
        assert res["source"] == "daily_temperature_csv"
        assert res["total_dataset_years"] == 75
        assert res["selected_years"] == 75
        assert res["reference_period"] == "1951-1975"
        assert len(res["districts"]) == 41
        assert len(res["time_series"]) == 75


def test_all_10_temperature_formulas_and_seasonal_missing_rules():
    # Minimal 12-month representative calendar array (Jan..Dec)
    months = np.array([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12], dtype=np.int16)
    tmax = np.array([20.0, 22.0, 30.0, 40.0, 42.0, 45.0, 35.0, 34.0, 33.0, 31.0, 27.0, 21.0], dtype=float)
    tmin = np.array([5.0, 10.0, 14.0, 20.0, 24.0, 28.0, 26.0, 25.0, 23.0, np.nan, 12.0, 8.0], dtype=float)

    # Tmax ignores no missing -> mean of all 12
    assert calculate_single_temperature_index(tmax, tmin, months, "Tmax") == pytest.approx(tmax.mean())
    # Tmin has 1 NaN in Oct -> mean of 11 finite values (never replaced with 0)
    assert calculate_single_temperature_index(tmax, tmin, months, "Tmin") == pytest.approx(
        tmin[np.isfinite(tmin)].mean()
    )
    # Tavg & DTR skip Oct where Tmin is NaN
    valid_both = np.isfinite(tmax) & np.isfinite(tmin)
    assert calculate_single_temperature_index(tmax, tmin, months, "Tavg") == pytest.approx(
        ((tmax[valid_both] + tmin[valid_both]) / 2.0).mean()
    )
    assert calculate_single_temperature_index(tmax, tmin, months, "DTR") == pytest.approx(
        (tmax[valid_both] - tmin[valid_both]).mean()
    )
    # Tsumm = Mar, Apr, May mean of Tmax -> (30 + 40 + 42) / 3
    assert calculate_single_temperature_index(tmax, tmin, months, "Tsumm") == pytest.approx((30.0 + 40.0 + 42.0) / 3.0)
    # Twin = Dec, Jan, Feb within SAME calendar year -> (5 + 10 + 8) / 3
    assert calculate_single_temperature_index(tmax, tmin, months, "Twin") == pytest.approx((5.0 + 10.0 + 8.0) / 3.0)
    # T40D: >= 40 (40.0, 42.0, 45.0) -> 3
    assert calculate_single_temperature_index(tmax, tmin, months, "T40D") == 3
    # T10D: <= 10 (5.0, 10.0, 8.0) -> 3 (strict boundary check: 10.0 included)
    assert calculate_single_temperature_index(tmax, tmin, months, "T10D") == 3
    # T90p: strictly > threshold (35.0 -> 40, 42, 45 = 3; threshold=40.0 -> 42, 45 = 2)
    assert calculate_single_temperature_index(tmax, tmin, months, "T90p", t90=40.0) == 2
    # T10p: strictly < threshold (threshold=10.0 -> 5, 8 = 2; 10.0 excluded)
    assert calculate_single_temperature_index(tmax, tmin, months, "T10p", t10=10.0) == 2


def test_fixed_1951_1975_percentile_thresholds_and_hazen_method(tmp_path):
    # Varying Ajmer reference distribution across 1951-1975; hot 1976 shouldn't shift threshold.
    def mutator(dates, tmin_df, tmax_df):
        mask_ref = dates.year <= 1975
        ref_len = int(mask_ref.sum())
        tmax_df.loc[mask_ref, "AJMER"] = np.linspace(20.0, 40.0, ref_len)
        tmin_df.loc[mask_ref, "AJMER"] = np.linspace(5.0, 25.0, ref_len)
        mask_1976 = dates.year == 1976
        tmax_df.loc[mask_1976, "AJMER"] = 45.0
        tmin_df.loc[mask_1976, "AJMER"] = 4.0

    proj = _write_synthetic_temp_project(tmp_path, end_date="1976-12-31", mutator=mutator)
    ds = load_daily_temperature_from_paths(
        proj / "data" / "temperature" / "Minimum_Temp_districtwise_1951_2025_Raw.csv",
        proj / "data" / "temperature" / "Maximum_Temp_districtwise_1951_2025_Raw.csv",
        proj / "data" / "reference" / "district_name_crosswalk.csv",
    )
    expected_ref_tmax = np.linspace(20.0, 40.0, len(pd.date_range("1951-01-01", "1975-12-31", freq="D")))
    expected_ref_tmin = np.linspace(5.0, 25.0, len(pd.date_range("1951-01-01", "1975-12-31", freq="D")))
    assert ds.thresholds["Ajmer"][0] == pytest.approx(float(np.percentile(expected_ref_tmax, 90, method="hazen")))
    assert ds.thresholds["Ajmer"][1] == pytest.approx(float(np.percentile(expected_ref_tmin, 10, method="hazen")))

    # Querying 1976 alone still uses 1951-1975 baseline -> every leap day in 1976 (366 days) exceeds T90 and is < T10
    res_t90 = calculate_dynamic_temperature_indices(ds, "T90p", 1976, 1976, district="Ajmer")
    res_t10 = calculate_dynamic_temperature_indices(ds, "T10p", 1976, 1976, district="Ajmer")
    assert res_t90["reference_period"] == "1951-1975"
    assert res_t90["values"]["Ajmer"] == 366
    assert res_t10["values"]["Ajmer"] == 366


def test_date_misalignment_and_all_missing_year_handling(tmp_path):
    proj = _write_synthetic_temp_project(tmp_path, end_date="1975-12-31")
    tmin_path = proj / "data" / "temperature" / "Minimum_Temp_districtwise_1951_2025_Raw.csv"
    tmax_path = proj / "data" / "temperature" / "Maximum_Temp_districtwise_1951_2025_Raw.csv"
    cw_path = proj / "data" / "reference" / "district_name_crosswalk.csv"

    # Break date alignment by changing Tmax's last year to 1976 (shorter/different start/end)
    tmax_bad = pd.read_csv(tmax_path).iloc[1:].copy()
    bad_tmax_path = tmp_path / "bad_tmax.csv"
    tmax_bad.to_csv(bad_tmax_path, index=False)
    with pytest.raises(ValueError, match="do not match"):
        load_daily_temperature_from_paths(tmin_path, bad_tmax_path, cw_path)

    # All-missing year for one district in 1952 (Tmin completely NaN in 1952 -> Tmin, Tavg, DTR, Twin, T10p, T10D -> None)
    def nan_mutator(dates, tmin_df, tmax_df):
        tmin_df.loc[dates.year == 1952, "BARMER"] = np.nan

    proj_nan = _write_synthetic_temp_project(tmp_path / "nanproj", end_date="1975-12-31", mutator=nan_mutator)
    load_daily_temperature_dataset.cache_clear()
    app = create_app({"TESTING": True, "PROJECT_ROOT": proj_nan})
    client = app.test_client()

    for code in ("Tmin", "Tavg", "DTR", "Twin", "T10p", "T10D"):
        resp = client.get(f"/api/temperature-indices?index={code}&start_year=1951&end_year=1952&district=Barmer")
        assert resp.status_code == 200
        payload = json.loads(resp.data.decode("utf-8"))
        assert payload["time_series"][1]["year"] == 1952
        assert payload["time_series"][1]["value"] is None
        assert payload["valid_counts"]["Barmer"] == 1


def test_temperature_cache_reloads_when_source_csv_changes(tmp_path):
    proj = _write_synthetic_temp_project(tmp_path, end_date="1975-12-31")
    load_daily_temperature_dataset.cache_clear()

    first_ds = load_daily_temperature_dataset(str(proj))
    second_ds = load_daily_temperature_dataset(str(proj))
    assert first_ds is second_ds
    assert load_daily_temperature_dataset.cache_info().hits >= 1

    tmax_path = proj / "data" / "temperature" / "Maximum_Temp_districtwise_1951_2025_Raw.csv"
    df = pd.read_csv(tmax_path)
    df["AJMER"] = 33.4
    df.to_csv(tmax_path, index=False)
    stat = tmax_path.stat()
    os.utime(tmax_path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000_000))

    reloaded = load_daily_temperature_dataset(str(proj))
    assert reloaded is not first_ds
    res = calculate_dynamic_temperature_indices(reloaded, "Tmax", 1951, 1951, district="Ajmer")
    assert res["values"]["Ajmer"] == pytest.approx(33.4)


def test_temperature_api_routes_exports_and_ui_integration():
    load_daily_temperature_dataset.cache_clear()
    load_daily_rainfall_dataset.cache_clear()
    app = create_app({"TESTING": True})
    client = app.test_client()

    # 1. HTML includes both categories, Historical time period, and full 10-index catalog for Temperature
    page = client.get("/")
    assert page.status_code == 200
    html = page.data.decode("utf-8")
    assert '<option value="precipitation" selected>Precipitation</option>' in html
    assert '<option value="temperature">Temperature</option>' in html
    assert re.search(
        r'<option value="historical" selected>\s*Historical(?: IMD \(1951-2025\))?\s*</option>',
        html,
    )

    # Verify visual DOM order of filters: Category -> Index -> Time Period -> Region -> Range
    cat_pos = html.index('id="category-filter"')
    idx_pos = html.index('id="index-filter"')
    tp_pos = html.index('id="time-period-filter"')
    reg_pos = html.index('id="region-filter"')
    rng_pos = html.index('class="range-filter"')
    assert cat_pos < idx_pos < tp_pos < reg_pos < rng_pos

    catalog_match = re.search(r'<script id="index-catalog" type="application/json">(.*?)</script>', html, re.S)
    assert catalog_match is not None
    catalog = json.loads(catalog_match.group(1))
    assert [item["code"] for item in catalog["temperature"]] == list(TEMPERATURE_INDEX_NAMES)
    assert len(catalog["precipitation"]) == len(INDEX_NAMES)

    # 2. Temperature API all-district single-year and multi-year responses
    multi = client.get("/api/temperature-indices?time_period=historical&index=Tmax&start_year=1951&end_year=1955&district=Ajmer")
    assert multi.status_code == 200
    multi_json = multi.get_json()
    assert multi_json["category"] == "temperature"
    assert multi_json["index"] == "Tmax"
    assert multi_json["unit"] == "°C"
    assert multi_json["is_count"] is False
    assert len(multi_json["districts"]) == 41
    assert len(multi_json["time_series"]) == 5

    # Day count stays integer annually & single-year
    single_count = client.get("/api/temperature-indices?index=T40D&start_year=1970&end_year=1970&district=Jodhpur")
    assert single_count.status_code == 200
    count_json = single_count.get_json()
    assert count_json["is_count"] is True
    assert isinstance(count_json["values"]["Jodhpur"], int)
    assert isinstance(count_json["time_series"][0]["value"], int)

    # Invalid temperature params rejected with 400
    assert client.get("/api/temperature-indices?index=PRCP").status_code == 400
    assert client.get("/api/temperature-indices?category=precipitation").status_code == 400
    assert client.get("/api/temperature-indices?index=Tmax&start_year=1950&end_year=1960").status_code == 400
    assert client.get("/api/rainfall-indices?category=unknown").status_code == 400

    # 3. Temperature CSV export: all districts (Tavg -> 2 decimals), district Tmax -> 2 decimals, T40D -> whole integer
    csv_all = client.get("/api/temperature-indices/export?index=Tavg&start_year=1951&end_year=1955")
    assert csv_all.status_code == 200
    assert (
        csv_all.headers.get("Content-Disposition")
        == 'attachment; filename="rajasthan_temperature_Tavg_all_districts_1951_1955.csv"'
    )
    all_rows = list(csv.reader(io.StringIO(csv_all.data.decode("utf-8"))))
    assert all_rows[0] == ["District", "Category", "Index", "Start_Year", "End_Year", "Average_Value", "Valid_Observation_Count"]
    assert len(all_rows[1:]) == 41
    assert all_rows[1][1] == "Temperature"
    assert re.match(r"^-?\d+\.\d{2}$", all_rows[1][5])

    csv_tmax_dist = client.get("/api/temperature-indices/export?index=Tmax&start_year=1970&end_year=1972&district=Ajmer")
    assert csv_tmax_dist.status_code == 200
    tmax_rows = list(csv.reader(io.StringIO(csv_tmax_dist.data.decode("utf-8"))))
    assert len(tmax_rows[1:]) == 3
    for row in tmax_rows[1:]:
        assert re.match(r"^-?\d+\.\d{2}$", row[4])

    csv_count_single = client.get("/api/temperature-indices/export?index=T40D&start_year=1970&end_year=1970")
    assert csv_count_single.status_code == 200
    count_single_rows = list(csv.reader(io.StringIO(csv_count_single.data.decode("utf-8"))))
    assert len(count_single_rows[1:]) == 41
    assert count_single_rows[1][5].isdigit()

    csv_dist = client.get("/api/temperature-indices/export?index=T40D&start_year=1970&end_year=1972&district=Jodhpur")
    assert csv_dist.status_code == 200
    assert (
        csv_dist.headers.get("Content-Disposition")
        == 'attachment; filename="rajasthan_temperature_T40D_jodhpur_1970_1972.csv"'
    )
    dist_rows = list(csv.reader(io.StringIO(csv_dist.data.decode("utf-8"))))
    assert dist_rows[0] == ["Year", "District", "Category", "Index", "Value"]
    assert len(dist_rows[1:]) == 3
    for row in dist_rows[1:]:
        assert row[2] == "Temperature"
        assert row[3] == "T40D"
        assert row[4].isdigit()

    # 4. Precipitation API and CSV export remain 1 decimal place for average indices
    rain_resp = client.get("/api/rainfall-indices?index=PRCP&start_year=1951&end_year=1955&district=Ajmer")
    assert rain_resp.status_code == 200
    assert rain_resp.get_json()["category"] == "precipitation"
    assert rain_resp.get_json()["index"] == "PRCP"
    rain_csv = client.get("/api/rainfall-indices/export?index=PRCP&start_year=1951&end_year=1955")
    assert rain_csv.status_code == 200
    rain_rows = list(csv.reader(io.StringIO(rain_csv.data.decode("utf-8"))))
    assert re.match(r"^-?\d+\.\d$", rain_rows[1][4])

    # 5. Frontend JS supports category-specific formatting (2 decimals temp, 1 decimal rain, 0 decimals counts)
    js_source = (ROOT / "app" / "static" / "js" / "overview_map.js").read_text(encoding="utf-8")
    for snippet in (
        "populateIndexOptions",
        "/api/temperature-indices",
        "/api/temperature-indices/export?",
        "index-catalog",
        "isCountIndex",
        "numeric.toFixed(2)",
        "numeric.toFixed(1)",
        "%{y:.0f}",
        "%{y:.1f}",
        "%{y:.2f}",
    ):
        assert snippet in js_source
