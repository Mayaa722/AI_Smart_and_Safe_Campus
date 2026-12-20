"""Reads a student list or a grade list from an Excel (.xlsx) or CSV file.

The first filled row holds the column names. The names Moodle uses in its own exports are understood too.
"""
import csv
import io
import zipfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import PurePath

import openpyxl
from fastapi import UploadFile

from app.education.lectures import Refused

MAX_BYTES, MAX_ROWS, MAX_COLUMNS = 2 * 1024 * 1024, 2000, 60
MAX_UNPACKED = 50 * 1024 * 1024  # an .xlsx is a zip file: refuse one that grows without end

NAMES = {  # our column -> column names in the file, in lower case
    "number": ("student id", "student number", "id number", "student_id", "studentid", "id"),
    "email": ("email address", "email", "e-mail"),
    "name": ("full name", "name", "student name", "student"),
    "first": ("first name",), "last": ("last name", "surname"),
    "grade": ("grade", "score", "mark", "marks", "points"),
    "feedback": ("feedback", "feedback comments", "comment", "comments"),
}


@dataclass
class Row:
    line: int  # as the professor sees it in Excel
    cells: dict[str, str]


def read(file: UploadFile, grade_title: str | None = None) -> list[Row]:
    """grade_title: a column with the exam's own name also counts as the grade column."""
    data = file.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise Refused("The list is larger than 2 MB", 413)
    kind = PurePath(file.filename or "").suffix.lower()
    if kind not in (".xlsx", ".csv"):
        raise Refused("Upload an Excel (.xlsx) or CSV file", 422)
    try:
        table = _xlsx(data) if kind == ".xlsx" else _csv(data)
    except Refused:
        raise
    except Exception:  # a damaged file can fail in many ways inside the reader
        raise Refused("This file could not be read. Save it again as .xlsx or .csv and try once more.", 422) from None
    table = [(line, cells) for line, cells in table if any(cells)]
    if len(table) < 2:
        raise Refused("The list is empty. The first row holds the column names, then one row per student.", 422)
    if len(table) - 1 > MAX_ROWS:
        raise Refused(f"The list has more than {MAX_ROWS} students", 422)
    columns = _columns(table[0][1], grade_title)
    rows = []
    for line, cells in table[1:]:
        row = {ours: cells[i] if i < len(cells) else "" for ours, i in columns.items()}
        if not row.get("name"):
            row["name"] = f"{row.get('first', '')} {row.get('last', '')}".strip()
        rows.append(Row(line, row))
    return rows


def _columns(header: list[str], grade_title: str | None) -> dict[str, int]:
    names = [" ".join(h.lower().split()) for h in header]
    found = {}
    for ours, options in NAMES.items():
        i = next((names.index(option) for option in options if option in names), None)
        if i is not None:
            found[ours] = i
    if grade_title and "grade" not in found:
        title = " ".join(grade_title.lower().split())  # Moodle: "Quiz: Midterm (Real)"
        i = next((i for i, n in enumerate(names) if title in n and "feedback" not in n), None)
        if i is not None:
            found["grade"] = i
    return found


def _csv(data: bytes) -> list[tuple[int, list[str]]]:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = data.decode("utf-16")
    else:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("cp1256")  # Excel's plain CSV on an Arabic Windows; covers English as well
    first = next((line for line in text.splitlines() if line.strip()), "")
    separator = max(",;\t", key=first.count)
    return [(n, [c.strip() for c in row[:MAX_COLUMNS]])
            for n, row in enumerate(csv.reader(io.StringIO(text), delimiter=separator), 1)]


def _xlsx(data: bytes) -> list[tuple[int, list[str]]]:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        if sum(i.file_size for i in z.infolist()) > MAX_UNPACKED:
            raise Refused("The list is too large", 413)
    book = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    try:
        table = []
        for n, row in enumerate(book.worksheets[0].iter_rows(values_only=True, max_col=MAX_COLUMNS), 1):
            cells = [_text(v) for v in row]
            if any(cells):
                table.append((n, cells))
            if len(table) > MAX_ROWS + 1:
                break
        return table
    finally:
        book.close()


def _text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():  # Excel stores 221001234 as 221001234.0
        return str(int(value))
    if isinstance(value, datetime):
        return value.date().isoformat()
    return str(value).strip()
