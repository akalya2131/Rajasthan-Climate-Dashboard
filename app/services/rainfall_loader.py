"""Read the original Rajasthan rainfall workbook without altering source values."""

from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime, timedelta
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
_NS = {"main": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
@dataclass(frozen=True)
class RainfallRecord:
    raw_date: str | None
    date: datetime | None
    rainfall_values: dict[str, str | None]
@dataclass(frozen=True)
class RainfallData:
    workbook_path: Path
    sheet_name: str
    date_column: str | None
    district_columns: tuple[str, ...]
    records: tuple[RainfallRecord, ...]
    invalid_dates: tuple[str | None, ...]
    missing_values_by_district: dict[str, int]
    unexpected_columns: tuple[str, ...]
def _column_index(cell_reference: str) -> int:
    value = 0
    for character in re.match(r"[A-Z]+", cell_reference).group(0):
        value = value * 26 + ord(character) - 64
    return value - 1
def _shared_strings(workbook: zipfile.ZipFile) -> list[str]:
    if "xl/sharedStrings.xml" not in workbook.namelist():
        return []
    root = ET.fromstring(workbook.read("xl/sharedStrings.xml"))
    return ["".join(item.itertext()) for item in root.findall("main:si", _NS)]
def _cell_value(cell: ET.Element, shared_strings: list[str]) -> str | None:
    value_node = cell.find("main:v", _NS)
    if cell.get("t") == "inlineStr":
        return "".join(cell.itertext())
    if value_node is None:
        return None
    return shared_strings[int(value_node.text)] if cell.get("t") == "s" else value_node.text
def _parse_excel_date(raw_date: str | None) -> datetime | None:
    if not raw_date:
        return None
    text = raw_date.strip()
    for fmt in ("%d-%b-%Y", "%Y-%m-%d", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    try:
        serial = float(text)
    except ValueError:
        return None
    if 1 <= serial <= 100000:
        return datetime(1899, 12, 30) + timedelta(days=serial)
    return None


def load_rainfall_workbook(workbook_path: str | Path, expected_district_names: tuple[str, ...] | None = None) -> RainfallData:
    """Load the first worksheet and preserve each rainfall cell's stored value.

    No rainfall unit conversion, numeric coercion, row removal, or source-file write is performed.
    """
    path = Path(workbook_path)
    with zipfile.ZipFile(path) as workbook:
        shared_strings = _shared_strings(workbook)
        sheet_root = ET.fromstring(workbook.read("xl/worksheets/sheet1.xml"))
    rows: list[dict[int, str | None]] = []
    for xml_row in sheet_root.findall(".//main:sheetData/main:row", _NS):
        row = {_column_index(cell.get("r")): _cell_value(cell, shared_strings) for cell in xml_row.findall("main:c", _NS)}
        if row:
            rows.append(row)
    if not rows:
        raise ValueError("Workbook contains no worksheet rows.")
    header = rows[0]
    date_indexes = [index for index, value in header.items() if value and value.strip().lower() == "date"]
    date_index = date_indexes[0] if len(date_indexes) == 1 else None
    district_indexes = [index for index in sorted(header) if index != date_index]
    district_columns = tuple(str(header[index]) for index in district_indexes)
    invalid_dates: list[str | None] = []
    missing = {district: 0 for district in district_columns}
    records: list[RainfallRecord] = []
    for source_row in rows[1:]:
        raw_date = source_row.get(date_index) if date_index is not None else None
        parsed_date = _parse_excel_date(raw_date)
        if parsed_date is None:
            invalid_dates.append(raw_date)
        values = {str(header[index]): source_row.get(index) for index in district_indexes}
        for district, value in values.items():
            if value is None or value == "":
                missing[district] += 1
        records.append(RainfallRecord(raw_date=raw_date, date=parsed_date, rainfall_values=values))
    expected = set(expected_district_names or ())
    unexpected = tuple(column for column in district_columns if expected and column not in expected)
    return RainfallData(path, "Sheet1", str(header.get(date_index)) if date_index is not None else None, district_columns, tuple(records), tuple(invalid_dates), missing, unexpected)
