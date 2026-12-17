"""Moving old Scraper rows to the Scraper archive tab (no network: a fake spreadsheet records the batchUpdate)."""

from datetime import date

import pytest

from jobscraper.dedupe import TrackerIndex
from jobscraper.models import Job
from jobscraper.sheets import (
    ARCHIVE_TAB,
    SCRAPER_HEADER,
    SCRAPER_TAB,
    TabInfo,
    index_rows,
    old_row_blocks,
    parse_found_date,
    trim_requests,
    trim_scraper,
)

TODAY = date(2026, 12, 17)  # cutoff is Dec 3: rows found on Dec 3 stay, Dec 2 and earlier move


def row(found, n=1):
    return [found, "Acme", f"Frontend Engineer {n}", "Remote - US", f"https://job-boards.greenhouse.io/acme/jobs/{n}"]


@pytest.mark.parametrize(
    "cell, want",
    [
        ("2026-12-03 8:15", date(2026, 12, 3)),
        ("2026-12-03 08:15", date(2026, 12, 3)),
        ("2026-1-5 8:15:00", date(2026, 1, 5)),
        ("12/3/2026 8:15:00", date(2026, 12, 3)),
        ("12/03/2026", date(2026, 12, 3)),
        ("", None),
        ("Date Found", None),
        ("2026-13-40 8:15", None),
    ],
)
def test_parse_found_date(cell, want):
    assert parse_found_date(cell) == want


def test_old_row_blocks_keeps_recent_and_unreadable_rows():
    rows = [
        SCRAPER_HEADER,
        row("2026-11-20 9:30", 1),  # 1 old
        row("2026-12-02 23:59", 2),  # 2 old (15 days)
        row("2026-12-03 0:01", 3),  # 3 kept (exactly 14 days)
        row("", 4),  # 4 kept: blank date
        row("2026-11-30 8:00", 5),  # 5 old (out of order, e.g. a hand-added row)
        row("not a date", 6),  # 6 kept
        row("2026-12-16 14:20", 7),  # 7 kept
        [],  # 8 kept: blank row
    ]
    assert old_row_blocks(rows, TODAY) == [(1, 3), (5, 6)]


def test_old_row_blocks_nothing_old():
    assert old_row_blocks([SCRAPER_HEADER, row("2026-12-16 8:15")], TODAY) == []
    assert old_row_blocks([SCRAPER_HEADER], TODAY) == []
    assert old_row_blocks([], TODAY) == []


def test_trim_requests_copy_then_delete_bottom_first():
    scraper = TabInfo(sheet_id=1, data_rows=10, grid_rows=1000, grid_cols=10)
    archive = TabInfo(sheet_id=2, data_rows=357, grid_rows=1000, grid_cols=10)
    reqs = trim_requests([(1, 3), (5, 6)], scraper, archive, width=10)
    kinds = [next(iter(r)) for r in reqs]
    assert kinds == ["copyPaste", "copyPaste", "deleteDimension", "deleteDimension"]
    first, second = reqs[0]["copyPaste"], reqs[1]["copyPaste"]
    assert first["source"] == {
        "sheetId": 1,
        "startRowIndex": 1,
        "endRowIndex": 3,
        "startColumnIndex": 0,
        "endColumnIndex": 10,
    }
    # pasted straight after the archive's last row, in the order the rows were in Scraper
    assert (first["destination"]["sheetId"], first["destination"]["startRowIndex"]) == (2, 357)
    assert (first["destination"]["endRowIndex"], second["destination"]["startRowIndex"]) == (359, 359)
    assert second["destination"]["endRowIndex"] == 360
    # deletes run bottom-up so the earlier indexes are still right when they run
    assert [
        (r["deleteDimension"]["range"]["startIndex"], r["deleteDimension"]["range"]["endIndex"]) for r in reqs[2:]
    ] == [
        (5, 6),
        (1, 3),
    ]
    assert all(r["deleteDimension"]["range"]["sheetId"] == 1 for r in reqs[2:])


def test_trim_requests_grow_archive_grid_and_keep_a_spare_scraper_row():
    scraper = TabInfo(sheet_id=1, data_rows=4, grid_rows=4, grid_cols=10)  # every non-header row is old
    archive = TabInfo(sheet_id=2, data_rows=999, grid_rows=1000, grid_cols=8)
    reqs = trim_requests([(1, 4)], scraper, archive, width=10)
    dims = [r["appendDimension"] for r in reqs if "appendDimension" in r]
    assert {"sheetId": 2, "dimension": "ROWS", "length": 2} in dims
    assert {"sheetId": 2, "dimension": "COLUMNS", "length": 2} in dims
    assert {"sheetId": 1, "dimension": "ROWS", "length": 1} in dims
    # grid growth comes before the copy and delete that need it
    assert next(iter(reqs[-1])) == "deleteDimension" and all("appendDimension" in r for r in reqs[:3])


def test_trim_requests_nothing_to_move():
    assert trim_requests([], TabInfo(1, 2, 1000, 10), TabInfo(2, 1, 1000, 10), 10) == []


class FakeWorksheet:
    def __init__(self, title, sheet_id, rows, grid_rows=1000, grid_cols=10):
        self.title, self.id, self.rows = title, sheet_id, rows
        self.row_count, self.col_count = grid_rows, grid_cols

    def get_all_values(self):
        return self.rows


class FakeSpreadsheet:
    def __init__(self, *tabs):
        self.tabs = {t.title: t for t in tabs}
        self.batches = []

    def worksheet(self, title):
        import gspread

        if title not in self.tabs:
            raise gspread.WorksheetNotFound(title)
        return self.tabs[title]

    def batch_update(self, body):
        self.batches.append(body)


def test_trim_scraper_sends_one_batch_and_counts_rows():
    scraper = FakeWorksheet(SCRAPER_TAB, 11, [SCRAPER_HEADER, row("2026-11-20 9:30", 1), row("2026-12-16 8:15", 2)])
    archive = FakeWorksheet(ARCHIVE_TAB, 22, [SCRAPER_HEADER, row("2026-11-01 9:30", 9)])
    sh = FakeSpreadsheet(scraper, archive)
    assert trim_scraper(sh, TODAY) == 1
    assert len(sh.batches) == 1
    reqs = sh.batches[0]["requests"]
    assert reqs[0]["copyPaste"]["destination"]["startRowIndex"] == 2
    assert reqs[-1]["deleteDimension"]["range"] == {"sheetId": 11, "dimension": "ROWS", "startIndex": 1, "endIndex": 2}


def test_trim_scraper_dry_run_and_no_old_rows_write_nothing():
    scraper = FakeWorksheet(SCRAPER_TAB, 11, [SCRAPER_HEADER, row("2026-11-20 9:30")])
    sh = FakeSpreadsheet(scraper, FakeWorksheet(ARCHIVE_TAB, 22, [SCRAPER_HEADER]))
    assert trim_scraper(sh, TODAY, dry_run=True) == 1
    scraper.rows = [SCRAPER_HEADER, row("2026-12-16 8:15")]
    assert trim_scraper(sh, TODAY) == 0
    assert sh.batches == []
    assert trim_scraper(FakeSpreadsheet(), TODAY) == 0  # no Scraper tab yet


def test_archived_rows_still_count_as_tracked():
    """A job moved to the archive must not be appended to Scraper again (e.g. after the seen-jobs cache is lost)."""
    idx = index_rows({SCRAPER_TAB: [SCRAPER_HEADER], ARCHIVE_TAB: [SCRAPER_HEADER, row("2026-11-20 9:30", 123)]})
    job = Job(
        id="greenhouse:acme:123",
        source="greenhouse",
        company="Acme",
        title="Frontend Engineer 123",
        location="Remote - US",
        url="https://boards.greenhouse.io/acme/jobs/123",
    )
    assert isinstance(idx, TrackerIndex)
    assert idx.match(job, 0.9) == "url"


def test_load_tracker_index_reads_the_archive_tab():
    from jobscraper.sheets import load_tracker_index

    class Sh(FakeSpreadsheet):
        def worksheets(self):
            return list(self.tabs.values())

    archive = FakeWorksheet(ARCHIVE_TAB, 22, [SCRAPER_HEADER, row("2026-11-20 9:30", 7)])
    idx = load_tracker_index(Sh(FakeWorksheet(SCRAPER_TAB, 11, [SCRAPER_HEADER]), archive))
    assert "boards.greenhouse.io/acme/jobs/7" in idx.urls
