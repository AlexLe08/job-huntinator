"""`tracker queue` (decision 0003): read-only list of drafted, unsubmitted applications. Made-up rows only."""

import json

import pytest

from jobscraper import cli, tracker
from jobscraper.tracker import QueueItem, TrackerError, format_items, normalize_status, waiting_rows

HEADER = [
    "Company",
    "Role",
    "Last Updated",
    "Status",
    "Location",
    "Job Posting Link",
    "Tailored Resume",
    "Contact / Recruiter",
    "Next Step",
    "Follow-up By",
    "Notes",
]
DRAFTED = "Resume drafted – not submitted"


def row(company, role, status, link="https://example.com/jobs/1", resume="https://docs.example.com/d/abc"):
    return [company, role, "12/31/2026", status, "Remote (US)", link, resume, "", "Submit", "", ""]


def test_lists_only_drafted_rows_in_sheet_order():
    rows = [
        HEADER,
        row("Acme", "Frontend Engineer", "Applied"),
        row("Globex", "Software Engineer", DRAFTED, link="https://example.com/jobs/2"),
        row("Initech", "UI Engineer", DRAFTED, link="https://example.com/jobs/3"),
    ]
    items = waiting_rows(rows)
    assert [(i.company, i.row, i.posting_link) for i in items] == [
        ("Globex", 3, "https://example.com/jobs/2"),
        ("Initech", 4, "https://example.com/jobs/3"),
    ]
    assert items[0].resume_link == "https://docs.example.com/d/abc"
    assert items[0].location == "Remote (US)"


@pytest.mark.parametrize(
    "status",
    [
        "Resume drafted – not submitted",
        "Resume drafted - not submitted",
        "resume drafted — not submitted",
        "  Resume drafted–not submitted ",
        "Resume  drafted -  not submitted",
    ],
)
def test_status_match_ignores_dash_kind_case_and_spacing(status):
    assert normalize_status(status) == normalize_status(DRAFTED)
    assert len(waiting_rows([HEADER, row("Acme", "FE", status)])) == 1


@pytest.mark.parametrize("status", ["Applied", "Resume requested", "Resume drafted – submitted", ""])
def test_other_statuses_are_left_out(status):
    assert waiting_rows([HEADER, row("Acme", "FE", status)]) == []


def test_columns_are_found_by_header_name_not_position():
    header = ["Status", "Job Posting Link", "Role", "Company"]
    items = waiting_rows([header, [DRAFTED, "https://example.com/j", "FE", "Acme"]])
    assert items == [QueueItem(2, "Acme", "FE", "", "https://example.com/j", "", "", "")]


def test_short_rows_and_custom_status():
    rows = [HEADER, ["Acme", "FE", "", "Interviewing"]]
    assert [i.company for i in waiting_rows(rows, status="Interviewing")] == ["Acme"]


def test_missing_required_column_is_an_error():
    with pytest.raises(TrackerError, match="posting_link"):
        waiting_rows([["Company", "Role", "Status"], ["Acme", "FE", DRAFTED]])


def test_empty_tab_is_an_error():
    with pytest.raises(TrackerError):
        waiting_rows([])


def test_format_text_and_json():
    items = waiting_rows([HEADER, row("Globex", "Software Engineer", DRAFTED)])
    text = format_items(items)
    assert text.startswith("1 application(s) waiting:")
    assert "Globex – Software Engineer (Remote (US))" in text
    data = json.loads(format_items(items, as_json=True))
    assert data[0]["company"] == "Globex" and data[0]["row"] == 2
    assert format_items([]) == "No applications are waiting."


def test_cli_refuses_to_run_in_ci(monkeypatch, capsys):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setattr(tracker, "read_applications", lambda: pytest.fail("must not read the sheet in CI"))
    assert cli.main(["tracker", "queue"]) == 2
    assert "CI" in capsys.readouterr().err


def test_cli_prints_json(monkeypatch, capsys):
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.setattr(cli, "load_dotenv", lambda path: None)
    monkeypatch.setattr(tracker, "read_applications", lambda: [HEADER, row("Globex", "SWE", DRAFTED)])
    assert cli.main(["tracker", "queue", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)[0]["company"] == "Globex"


def test_reads_with_the_readonly_scope_only():
    assert tracker.READONLY_SCOPES == ["https://www.googleapis.com/auth/spreadsheets.readonly"]
