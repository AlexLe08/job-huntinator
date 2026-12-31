"""Read the Applications tab for `/fill-applications` (decision 0003). Read-only.

`tracker queue` lists the applications whose resume is drafted but not yet submitted. It opens the sheet with the
read-only Sheets scope and reads the Applications tab only. Its output holds tracker contents, so it refuses to run
in CI, where logs are public.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass

APPLICATIONS_TAB = "Applications"
READONLY_SCOPES = ["https://www.googleapis.com/auth/spreadsheets.readonly"]
DEFAULT_STATUS = "Resume drafted – not submitted"

# header names in the Applications tab, matched case-insensitively
COLUMNS = {
    "company": ("company",),
    "role": ("role", "title"),
    "status": ("status",),
    "location": ("location",),
    "posting_link": ("job posting link", "link", "url"),
    "resume_link": ("tailored resume", "resume"),
    "next_step": ("next step",),
    "last_updated": ("last updated",),
}
REQUIRED = ("company", "role", "status", "posting_link")


class TrackerError(RuntimeError):
    pass


@dataclass(frozen=True)
class QueueItem:
    row: int  # 1-based sheet row, for reading only: rows move when other tools archive them
    company: str
    role: str
    location: str
    posting_link: str
    resume_link: str
    next_step: str
    last_updated: str


_DASHES = re.compile(r"[\u2010-\u2015\u2212-]")


def normalize_status(value: str) -> str:
    """Lowercase, any dash as '-', spaces around dashes and runs of spaces collapsed."""
    s = _DASHES.sub("-", value or "").lower()
    s = re.sub(r"\s*-\s*", " - ", s)
    return re.sub(r"\s+", " ", s).strip()


def _locate(header: list[str]) -> dict[str, int | None]:
    h = [c.strip().lower() for c in header]
    found = {}
    for key, names in COLUMNS.items():
        found[key] = next((h.index(n) for n in names if n in h), None)
    missing = [k for k in REQUIRED if found[k] is None]
    if missing:
        raise TrackerError(f"Applications tab is missing columns: {', '.join(missing)}")
    return found


def _cell(row: list[str], i: int | None) -> str:
    return row[i].strip() if i is not None and i < len(row) else ""


def waiting_rows(rows: list[list[str]], status: str = DEFAULT_STATUS) -> list[QueueItem]:
    """Rows of the Applications tab (header first) whose Status matches `status`, in sheet order."""
    if not rows:
        raise TrackerError("Applications tab is empty")
    cols = _locate(rows[0])
    want = normalize_status(status)
    items = []
    for n, row in enumerate(rows[1:], start=2):
        if normalize_status(_cell(row, cols["status"])) != want:
            continue
        items.append(
            QueueItem(
                row=n,
                company=_cell(row, cols["company"]),
                role=_cell(row, cols["role"]),
                location=_cell(row, cols["location"]),
                posting_link=_cell(row, cols["posting_link"]),
                resume_link=_cell(row, cols["resume_link"]),
                next_step=_cell(row, cols["next_step"]),
                last_updated=_cell(row, cols["last_updated"]),
            )
        )
    return items


def format_items(items: list[QueueItem], as_json: bool = False) -> str:
    if as_json:
        return json.dumps([asdict(i) for i in items], indent=2, ensure_ascii=False)
    if not items:
        return "No applications are waiting."
    lines = [f"{len(items)} application(s) waiting:"]
    for k, i in enumerate(items, 1):
        lines.append(f"{k}. {i.company} – {i.role}" + (f" ({i.location})" if i.location else ""))
        lines.append(f"   posting: {i.posting_link or '(none)'}")
        lines.append(f"   resume:  {i.resume_link or '(none)'}")
    return "\n".join(lines)


def in_ci() -> bool:
    return os.environ.get("CI", "").lower() == "true" or os.environ.get("GITHUB_ACTIONS", "").lower() == "true"


def read_applications() -> list[list[str]]:
    """All values of the Applications tab, through the read-only Sheets scope."""
    import gspread

    from .sheets import credentials_from_env

    sheet_id, info = credentials_from_env()
    gc = gspread.service_account_from_dict(info, scopes=READONLY_SCOPES)
    try:
        return gc.open_by_key(sheet_id).worksheet(APPLICATIONS_TAB).get_all_values()
    except gspread.WorksheetNotFound as e:
        raise TrackerError(f"tab {APPLICATIONS_TAB!r} not found") from e
