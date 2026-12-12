import csv
import re
import struct
import unittest
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CROSSWALK_PATH = ROOT / "data" / "reference" / "district_name_crosswalk.csv"
WORKBOOK_PATH = ROOT / "data" / "raw" / "Complete_RJ_Districtwise_rainfall_1951-2025 (1).xlsx"
GIS_BASE = ROOT / "data" / "geo" / "Final_RJ_411_Districts_GCS.shp" / "Final_RJ_41_Districts_GCS"
NAMESPACE = {"main": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
EXPECTED_BANSWARA_GIS_VALUE = "Banswara\r\nBanswara\r\nBanswara\r\nBanswara"


def _column_index(cell_reference):
    value = 0
    for character in re.match(r"[A-Z]+", cell_reference).group(0):
        value = value * 26 + ord(character) - 64
    return value - 1


def excel_district_names():
    with zipfile.ZipFile(WORKBOOK_PATH) as workbook:
        shared_root = ET.fromstring(workbook.read("xl/sharedStrings.xml"))
        shared_strings = ["".join(item.itertext()) for item in shared_root.findall("main:si", NAMESPACE)]
        sheet_root = ET.fromstring(workbook.read("xl/worksheets/sheet1.xml"))
        header_row = sheet_root.find(".//main:sheetData/main:row", NAMESPACE)
        columns = {}
        for cell in header_row.findall("main:c", NAMESPACE):
            value_node = cell.find("main:v", NAMESPACE)
            value = shared_strings[int(value_node.text)] if cell.get("t") == "s" else value_node.text
            columns[_column_index(cell.get("r"))] = value
    return [columns[index] for index in sorted(columns) if index != 0]


def gis_district_names_and_record_count():
    with open(GIS_BASE.with_suffix(".dbf"), "rb") as dbf_file:
        header = dbf_file.read(32)
        record_count = struct.unpack("<I", header[4:8])[0]
        header_length = struct.unpack("<H", header[8:10])[0]
        record_length = struct.unpack("<H", header[10:12])[0]
        fields = []
        while dbf_file.tell() < header_length - 1:
            descriptor = dbf_file.read(32)
            if not descriptor or descriptor[0] == 13:
                break
            fields.append((descriptor[:11].split(b"\0")[0].decode("ascii"), descriptor[16]))
        district_field_index = [name for name, _ in fields].index("DISTRICT")
        dbf_file.seek(header_length)
        names = []
        for _ in range(record_count):
            record = dbf_file.read(record_length)
            if not record or record[:1] == b"*":
                continue
            position = 1
            values = []
            for _, width in fields:
                values.append(record[position:position + width].decode("cp1252").rstrip(" "))
                position += width
            names.append(values[district_field_index])
    return names, record_count


def shapefile_feature_count():
    with open(GIS_BASE.with_suffix(".shx"), "rb") as index_file:
        header = index_file.read(100)
    file_length_bytes = struct.unpack(">I", header[24:28])[0] * 2
    return (file_length_bytes - 100) // 8


class DistrictCrosswalkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(CROSSWALK_PATH, newline="", encoding="utf-8") as crosswalk_file:
            cls.rows = list(csv.DictReader(crosswalk_file))
        cls.excel_names = excel_district_names()
        cls.gis_names, cls.gis_record_count = gis_district_names_and_record_count()

    def test_crosswalk_contains_exactly_41_districts(self):
        self.assertEqual(41, len(self.rows))

    def test_standardized_names_are_unique(self):
        standardized_names = [row["standardized_name"] for row in self.rows]
        self.assertEqual(len(standardized_names), len(set(standardized_names)))

    def test_approved_corrections_are_exact(self):
        jodhpur = next(row for row in self.rows if row["excel_original_name"] == "Jodhpur ")
        banswara = next(row for row in self.rows if row["excel_original_name"] == "Banswara")
        self.assertEqual("Jodhpur", jodhpur["gis_original_name"])
        self.assertEqual("Jodhpur", jodhpur["standardized_name"])
        self.assertEqual(EXPECTED_BANSWARA_GIS_VALUE, banswara["gis_original_name"])
        self.assertEqual("Banswara", banswara["standardized_name"])
        self.assertEqual("Approved", jodhpur["approval_status"])
        self.assertEqual("Approved", banswara["approval_status"])

    def test_other_39_names_are_unchanged(self):
        exceptions = {"Jodhpur ", "Banswara"}
        unchanged_rows = [row for row in self.rows if row["excel_original_name"] not in exceptions]
        self.assertEqual(39, len(unchanged_rows))
        for row in unchanged_rows:
            self.assertEqual(row["excel_original_name"], row["gis_original_name"])
            self.assertEqual(row["excel_original_name"], row["standardized_name"])

    def test_every_excel_district_maps_once(self):
        self.assertEqual(self.excel_names, [row["excel_original_name"] for row in self.rows])
        self.assertEqual(41, len(set(row["excel_original_name"] for row in self.rows)))

    def test_every_gis_district_maps_once(self):
        self.assertEqual(set(self.gis_names), set(row["gis_original_name"] for row in self.rows))
        self.assertEqual(41, len(set(row["gis_original_name"] for row in self.rows)))

    def test_standardized_excel_and_gis_sets_match(self):
        standardized_excel = {row["standardized_name"] for row in self.rows}
        standardized_gis = {row["standardized_name"] for row in self.rows}
        self.assertEqual(standardized_excel, standardized_gis)

    def test_actual_sources_each_contain_41_district_records_or_features(self):
        self.assertEqual(41, len(self.excel_names))
        self.assertEqual(41, self.gis_record_count)
        self.assertEqual(41, len(self.gis_names))
        self.assertEqual(41, shapefile_feature_count())


if __name__ == "__main__":
    unittest.main()
