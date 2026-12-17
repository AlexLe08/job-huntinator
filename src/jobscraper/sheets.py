"""Google Sheets I/O.

Reads Applications/Archive/Leads (and Scraper, Scraper archive) for dedupe, appends new matches to Scraper, and moves
Scraper rows older than TRIM_AFTER_DAYS into the Scraper archive tab. It never edits any other tab.
"""

from __future__ import annotations

import json
import logging
import os
import re
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from .dedupe import TrackerIndex

log = logging.getLogger(__name__)

SCRAPER_TAB = "Scraper"
SCRAPER_HEADER = ["Date Found", "Company", "Role", "Location", "Link", "Posted", "Comp", "ATS", "Tier", "Flags"]
ARCHIVE_TAB = "Scraper archive"
TRIM_AFTER_DAYS = 14
TRACKER_TABS = ["Applications", "Archive", "Leads", SCRAPER_TAB, ARCHIVE_TAB]
OPTIONAL_TABS = {SCRAPER_TAB, ARCHIVE_TAB}  # created by this code, so a missing one is not worth a warning
LINK_HEADERS = ("job posting link", "link", "url")
SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]


class SheetsNotConfigured(RuntimeError):
    pass


def credentials_from_env() -> tuple[str, dict[str, Any]]:
    sheet_id = os.environ.get("GOOGLE_SHEET_ID", "").strip()
    raw = os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip()
    if not sheet_id or not raw:
        raise SheetsNotConfigured("set GOOGLE_SHEET_ID and GOOGLE_SERVICE_ACCOUNT_JSON")
    if not raw.startswith("{") and os.path.exists(raw):  # allow a path locally
        with open(raw) as fh:
            raw = fh.read()
    return sheet_id, json.loads(raw)


def open_sheet():
    import gspread

    sheet_id, info = credentials_from_env()
    gc = gspread.service_account_from_dict(info, scopes=SCOPES)
    return gc.open_by_key(sheet_id)


def _col(header: list[str], *names: str) -> int | None:
    h = [c.strip().lower() for c in header]
    for n in names:
        if n in h:
            return h.index(n)
    return None


def _cell(row: list[str], i: int | None) -> str:
    return row[i].strip() if i is not None and i < len(row) else ""


def index_rows(tab_rows: dict[str, list[list[str]]]) -> TrackerIndex:
    """Build a dedupe index from {tab name: rows incl. header}. Columns are located by header name."""
    idx = TrackerIndex()
    for tab, rows in tab_rows.items():
        if not rows:
            continue
        header = rows[0]
        ci, ri, li = _col(header, "company"), _col(header, "role", "title"), _col(header, *LINK_HEADERS)
        if li is None:
            log.warning("tab %s has no link column; matching on company+role only", tab)
        for row in rows[1:]:
            idx.add(_cell(row, ci), _cell(row, ri), _cell(row, li))
    return idx


def load_tracker_index(sh) -> TrackerIndex:
    titles = {ws.title: ws for ws in sh.worksheets()}
    rows = {}
    for tab in TRACKER_TABS:
        if tab in titles:
            rows[tab] = titles[tab].get_all_values()
        elif tab not in OPTIONAL_TABS:
            log.warning("tracker tab %r not found", tab)
    return index_rows(rows)


def ensure_scraper_tab(sh):
    import gspread

    try:
        ws = sh.worksheet(SCRAPER_TAB)
    except gspread.WorksheetNotFound:
        ws = sh.add_worksheet(SCRAPER_TAB, rows=1000, cols=len(SCRAPER_HEADER))
        ws.append_row(SCRAPER_HEADER, value_input_option="RAW")
        ws.freeze(rows=1)
        return ws
    if not ws.row_values(1):
        ws.append_row(SCRAPER_HEADER, value_input_option="RAW")
    return ws


def append_rows(sh, rows: list[list[str]]) -> None:
    if not rows:
        return
    ws = ensure_scraper_tab(sh)
    # USER_ENTERED so the Link renders as a clickable URL; values are escaped against formula injection.
    ws.append_rows([[_safe(v) for v in r] for r in rows], value_input_option="USER_ENTERED")


def _safe(v: Any) -> str:
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@") else s


# ------------------------------------------------------------ trimming the Scraper tab

_ISO_DATE = re.compile(r"^\s*(\d{4})-(\d{1,2})-(\d{1,2})")
_US_DATE = re.compile(r"^\s*(\d{1,2})/(\d{1,2})/(\d{4})")


def parse_found_date(value: str) -> date | None:
    """The date part of a Date Found cell, as Sheets shows it ("2026-12-03 8:15"). None if it can't be read."""
    try:
        if m := _ISO_DATE.match(value or ""):
            return date(int(m[1]), int(m[2]), int(m[3]))
        if m := _US_DATE.match(value or ""):
            return date(int(m[3]), int(m[1]), int(m[2]))
    except ValueError:
        return None
    return None


def old_row_blocks(rows: list[list[str]], today: date, days: int = TRIM_AFTER_DAYS) -> list[tuple[int, int]]:
    """Contiguous runs of rows whose Date Found is more than `days` before `today`.

    `rows` is the whole tab including the header (row index 0). Returns 0-based, end-exclusive (start, end) row
    indexes in ascending order. Rows with a blank or unreadable date are always kept.
    """
    cutoff = today - timedelta(days=days)
    blocks: list[tuple[int, int]] = []
    for i, row in enumerate(rows[1:], start=1):
        found = parse_found_date(row[0] if row else "")
        if found is None or found >= cutoff:
            continue
        if blocks and blocks[-1][1] == i:
            blocks[-1] = (blocks[-1][0], i + 1)
        else:
            blocks.append((i, i + 1))
    return blocks


@dataclass
class TabInfo:
    sheet_id: int
    data_rows: int  # rows with any value, header included
    grid_rows: int
    grid_cols: int


def trim_requests(blocks: list[tuple[int, int]], scraper: TabInfo, archive: TabInfo, width: int) -> list[dict]:
    """One batchUpdate that copies `blocks` to the end of the archive tab, then deletes them from Scraper.

    A batchUpdate is applied all or nothing, so a failure can never leave rows copied but not deleted (duplicates in
    the archive) or deleted but not copied (lost rows). The copy keeps values and formatting exactly as they are.
    """
    n = sum(end - start for start, end in blocks)
    if not n:
        return []
    reqs: list[dict] = []
    if (extra := archive.data_rows + n - archive.grid_rows) > 0:
        reqs.append(_append_dim(archive.sheet_id, "ROWS", extra))
    if (extra := width - archive.grid_cols) > 0:
        reqs.append(_append_dim(archive.sheet_id, "COLUMNS", extra))
    # Sheets refuses to delete every non-frozen row, so keep one spare row below the data.
    if blocks[-1][1] >= scraper.grid_rows:
        reqs.append(_append_dim(scraper.sheet_id, "ROWS", 1))
    dest = archive.data_rows
    for start, end in blocks:
        reqs.append(
            {
                "copyPaste": {
                    "source": _grid(scraper.sheet_id, start, end, width),
                    "destination": _grid(archive.sheet_id, dest, dest + end - start, width),
                    "pasteType": "PASTE_NORMAL",
                }
            }
        )
        dest += end - start
    for start, end in reversed(blocks):  # bottom first, so earlier indexes stay valid
        reqs.append(
            {
                "deleteDimension": {
                    "range": {"sheetId": scraper.sheet_id, "dimension": "ROWS", "startIndex": start, "endIndex": end}
                }
            }
        )
    return reqs


def _append_dim(sheet_id: int, dim: str, length: int) -> dict:
    return {"appendDimension": {"sheetId": sheet_id, "dimension": dim, "length": length}}


def _grid(sheet_id: int, start: int, end: int, width: int) -> dict:
    return {
        "sheetId": sheet_id,
        "startRowIndex": start,
        "endRowIndex": end,
        "startColumnIndex": 0,
        "endColumnIndex": width,
    }


def ensure_archive_tab(sh):
    import gspread

    try:
        return sh.worksheet(ARCHIVE_TAB)
    except gspread.WorksheetNotFound:
        ws = sh.add_worksheet(ARCHIVE_TAB, rows=1000, cols=len(SCRAPER_HEADER))
        ws.append_row(SCRAPER_HEADER, value_input_option="RAW")
        ws.freeze(rows=1)
        return ws


def trim_scraper(sh, today: date, days: int = TRIM_AFTER_DAYS, dry_run: bool = False) -> int:
    """Move Scraper rows found more than `days` before `today` (US Eastern) to the Scraper archive tab.

    Returns how many rows were moved (or would be, with dry_run). Reads the tab fresh, right before the write,
    so rows appended earlier in this run are counted correctly.
    """
    import gspread

    try:
        scraper = sh.worksheet(SCRAPER_TAB)
    except gspread.WorksheetNotFound:
        return 0
    rows = scraper.get_all_values()
    blocks = old_row_blocks(rows, today, days)
    n = sum(end - start for start, end in blocks)
    if not n or dry_run:
        return n
    archive = ensure_archive_tab(sh)
    archive_rows = archive.get_all_values()
    width = max(len(SCRAPER_HEADER), max(len(r) for r in rows))
    reqs = trim_requests(
        blocks,
        TabInfo(scraper.id, len(rows), scraper.row_count, scraper.col_count),
        TabInfo(archive.id, max(len(archive_rows), 1), archive.row_count, archive.col_count),
        width,
    )
    sh.batch_update({"requests": reqs})
    return n
