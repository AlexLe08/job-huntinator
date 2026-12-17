"""End-to-end pipeline tests with mocked HTTP (respx) and fixture payloads."""

import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest
import respx
from conftest import load_fixture

from jobscraper import cli
from jobscraper.companies import Company
from jobscraper.dedupe import TrackerIndex
from jobscraper.filters import FilterConfig
from jobscraper.http import PoliteClient
from jobscraper.run import fetch_all, select
from jobscraper.state import State

NOW = datetime(2026, 11, 22, 12, 0, tzinfo=UTC)
CFG = FilterConfig.load()


def gh_board(*jobs):
    return {"jobs": list(jobs), "meta": {"total": len(jobs)}}


def gh_job(i, title, location="Remote - US", posted=NOW - timedelta(hours=3)):
    return {
        "id": i,
        "title": title,
        "absolute_url": f"https://job-boards.greenhouse.io/acme/jobs/{i}",
        "location": {"name": location},
        "first_published": posted.isoformat(),
        "updated_at": posted.isoformat(),
        "content": "&lt;p&gt;Build UIs in React.&lt;/p&gt;",
        "departments": [],
    }


def clients():
    return {k: PoliteClient(delay=0, retries=1, backoff_base=0) for k in ("greenhouse", "lever", "ashby")}


@respx.mock
def test_pipeline_fresh_filtered_and_failure_tolerant():
    respx.get("https://boards-api.greenhouse.io/v1/boards/acme/jobs").mock(
        return_value=httpx.Response(
            200,
            json=gh_board(
                gh_job(1, "Frontend Engineer"),
                gh_job(2, "Staff Frontend Engineer"),
                gh_job(3, "Frontend Engineer", location="London, UK"),
                gh_job(4, "Frontend Engineer II", posted=NOW - timedelta(days=20)),  # old -> flood guard
                gh_job(5, "Senior Web Developer", location="Boston, MA"),
            ),
        )
    )
    respx.get("https://api.lever.co/v0/postings/spotify").mock(
        return_value=httpx.Response(200, json=load_fixture("lever_spotify.json"))
    )
    respx.get("https://api.ashbyhq.com/posting-api/job-board/broken").mock(return_value=httpx.Response(500))
    companies = [
        Company("Acme", "greenhouse", "acme", "boston"),
        Company("Spotify", "lever", "spotify"),
        Company("Broken", "ashby", "broken"),
    ]
    feeds = fetch_all(companies, clients())
    assert [f.error is not None for f in feeds] == [False, False, True]

    state = State()
    r = select(feeds, state, CFG, NOW)
    got = [(m.job.title, m.job.flags, m.location_class) for m in r.matches]
    assert got == [("Frontend Engineer", [], "us_remote"), ("Senior Web Developer", ["senior"], "MA")]
    assert "greenhouse:acme" in state.feeds and "ashby:broken" not in state.feeds

    # Second run, 6h later: one brand-new posting appears; earlier ones already reported.
    state.mark_reported([m.job.id for m in r.matches], NOW)
    respx.get("https://boards-api.greenhouse.io/v1/boards/acme/jobs").mock(
        return_value=httpx.Response(
            200,
            json=gh_board(gh_job(1, "Frontend Engineer"), gh_job(6, "UI Engineer", posted=NOW - timedelta(days=60))),
        )
    )
    later = NOW + timedelta(hours=6)
    r2 = select(fetch_all(companies[:1], clients()), state, CFG, later)
    assert [m.job.title for m in r2.matches] == ["UI Engineer"]  # new on a known feed: fresh by first-seen


def test_select_skips_tracked_jobs():
    from jobscraper.run import FeedResult
    from jobscraper.sources import greenhouse

    c = Company("Acme", "greenhouse", "acme")
    jobs = [greenhouse.normalize(gh_job(1, "Frontend Engineer"), c)]
    idx = TrackerIndex()
    idx.add("Acme", "Front-End Engineer", "")
    r = select([FeedResult("greenhouse:acme", c, jobs)], State(), CFG, NOW, idx)
    assert r.matches == [] and r.already_tracked[0][1] == "company+title"


@respx.mock
def test_cli_dry_run_writes_nothing(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("GOOGLE_SHEET_ID", raising=False)
    monkeypatch.delenv("GOOGLE_SERVICE_ACCOUNT_JSON", raising=False)
    monkeypatch.setattr(cli, "ROOT", tmp_path)  # no .env, outputs would land here
    monkeypatch.setattr("jobscraper.run.make_clients", clients)
    monkeypatch.setattr("jobscraper.run.now_utc", lambda: NOW)
    companies = tmp_path / "companies.yaml"
    companies.write_text("companies:\n  - {company: Acme, ats: greenhouse, token: acme, tier: boston}\n")
    respx.get("https://boards-api.greenhouse.io/v1/boards/acme/jobs").mock(
        return_value=httpx.Response(200, json=gh_board(gh_job(1, "Frontend Engineer")))
    )
    state_path = tmp_path / "state" / "seen.json"

    rc = cli.main(["run", "--dry-run", "--no-feeds", "--companies", str(companies), "--state", str(state_path)])
    out = capsys.readouterr()
    assert rc == 0
    assert "Frontend Engineer" in out.out
    assert not state_path.exists()
    assert not (tmp_path / "data").exists()


@respx.mock
def test_cli_no_sheet_run_writes_state_and_json_then_reports_once(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("GOOGLE_SHEET_ID", raising=False)
    monkeypatch.delenv("GOOGLE_SERVICE_ACCOUNT_JSON", raising=False)
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    monkeypatch.setattr("jobscraper.run.make_clients", clients)
    monkeypatch.setattr("jobscraper.run.now_utc", lambda: NOW)
    monkeypatch.setattr(
        "jobscraper.run.default_paths", lambda root: {"state": tmp_path / "seen.json", "matches": tmp_path / "matches"}
    )
    companies = tmp_path / "companies.yaml"
    companies.write_text("companies:\n  - {company: Acme, ats: greenhouse, token: acme}\n")
    respx.get("https://boards-api.greenhouse.io/v1/boards/acme/jobs").mock(
        return_value=httpx.Response(200, json=gh_board(gh_job(1, "Frontend Engineer")))
    )

    assert cli.main(["run", "--no-sheet", "--no-feeds", "--companies", str(companies)]) == 0
    data = json.loads((tmp_path / "matches" / "2026-11-22.json").read_text())
    assert [d["title"] for d in data] == ["Frontend Engineer"]
    assert data[0]["location_class"] == "us_remote"
    capsys.readouterr()
    assert cli.main(["run", "--no-sheet", "--no-feeds", "--companies", str(companies)]) == 0
    assert "(no new matches)" in capsys.readouterr().out


def test_cli_real_run_requires_sheet(tmp_path, monkeypatch):
    monkeypatch.delenv("GOOGLE_SHEET_ID", raising=False)
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    companies = tmp_path / "companies.yaml"
    companies.write_text("companies:\n  - {company: Acme, ats: greenhouse, token: acme}\n")
    assert cli.main(["run", "--no-feeds", "--companies", str(companies)]) == 2


@respx.mock
def test_cli_quiet_prints_no_job_details(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("GOOGLE_SHEET_ID", raising=False)
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    monkeypatch.setattr("jobscraper.run.make_clients", clients)
    monkeypatch.setattr("jobscraper.run.now_utc", lambda: NOW)
    companies = tmp_path / "companies.yaml"
    companies.write_text("companies:\n  - {company: Acme, ats: greenhouse, token: acme}\n")
    respx.get("https://boards-api.greenhouse.io/v1/boards/acme/jobs").mock(
        return_value=httpx.Response(200, json=gh_board(gh_job(1, "Frontend Engineer")))
    )
    assert cli.main(["run", "--dry-run", "--quiet", "--explain", "--no-feeds", "--companies", str(companies)]) == 0
    out = capsys.readouterr()
    assert "Frontend Engineer" not in out.out + out.err
    assert "1 new matches" in out.err


@respx.mock
def test_cli_quiet_failures_leak_no_titles_or_job_links(tmp_path, monkeypatch, capsys, caplog):
    """CI logs are public. Even when boards and enrichment fail, --quiet output must hold no job titles or links."""
    from jobscraper.http import FetchError

    monkeypatch.delenv("GOOGLE_SHEET_ID", raising=False)
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    monkeypatch.setattr("jobscraper.run.make_clients", clients)
    monkeypatch.setattr("jobscraper.run.now_utc", lambda: NOW)
    job_url = "https://job-boards.greenhouse.io/acme/jobs/7"

    def make_enricher(_clients):
        def enrich(job, company):
            raise FetchError(f"giving up on {job.url}: HTTP 429 for {job.url}", 429)

        return enrich

    monkeypatch.setattr("jobscraper.run.make_enricher", make_enricher)
    companies = tmp_path / "companies.yaml"
    companies.write_text(
        "companies:\n  - {company: Acme, ats: greenhouse, token: acme}\n  - {company: Beta, ats: lever, token: beta}\n"
    )
    no_desc = dict(gh_job(7, "Frontend Engineer, Zephyr Team"), content="")
    respx.get("https://boards-api.greenhouse.io/v1/boards/acme/jobs").mock(
        return_value=httpx.Response(200, json=gh_board(no_desc))
    )
    respx.get(url__startswith="https://api.lever.co/v0/postings/beta").mock(return_value=httpx.Response(500))
    with caplog.at_level("WARNING"):
        rc = cli.main(["run", "--dry-run", "--quiet", "--explain", "--no-feeds", "--companies", str(companies)])
    assert rc == 0
    out = capsys.readouterr()
    logged = out.out + out.err + caplog.text
    assert "enrich failed" in logged and "fetch failed" in logged  # both failure paths were exercised
    assert "Frontend Engineer, Zephyr Team" not in logged
    assert job_url not in logged and "/jobs/7" not in logged


def _two_ats_companies(tmp_path):
    companies = tmp_path / "companies.yaml"
    companies.write_text(
        "companies:\n  - {company: Acme, ats: greenhouse, token: acme}\n  - {company: Beta, ats: lever, token: beta}\n"
    )
    return companies


def _mock_two_boards():
    gh = respx.get("https://boards-api.greenhouse.io/v1/boards/acme/jobs").mock(
        return_value=httpx.Response(200, json=gh_board(gh_job(1, "Frontend Engineer")))
    )
    lv = respx.get(url__startswith="https://api.lever.co/v0/postings/beta").mock(
        return_value=httpx.Response(200, json=[])
    )
    return gh, lv


@respx.mock
def test_cli_ats_polls_only_that_ats_and_no_feeds(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("GOOGLE_SHEET_ID", raising=False)
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    monkeypatch.setattr("jobscraper.run.make_clients", clients)
    monkeypatch.setattr("jobscraper.run.now_utc", lambda: NOW)
    gh, lv = _mock_two_boards()
    rc = cli.main(["run", "--dry-run", "--ats", "greenhouse", "--companies", str(_two_ats_companies(tmp_path))])
    err = capsys.readouterr().err
    assert rc == 0
    assert gh.called and not lv.called
    # A board-only pass: feeds stay with the main (CI) pass so they aren't reported twice.
    assert "polling 1 boards + feeds: none" in err


@respx.mock
def test_cli_skip_ats_drops_that_ats(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("GOOGLE_SHEET_ID", raising=False)
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    monkeypatch.setattr("jobscraper.run.make_clients", clients)
    monkeypatch.setattr("jobscraper.run.now_utc", lambda: NOW)
    gh, lv = _mock_two_boards()
    args = [
        "run",
        "--dry-run",
        "--no-feeds",
        "--skip-ats",
        "greenhouse",
        "--companies",
        str(_two_ats_companies(tmp_path)),
    ]
    assert cli.main(args) == 0
    assert lv.called and not gh.called
    assert "polling 1 boards" in capsys.readouterr().err


@respx.mock
def test_cli_ats_with_explicit_feeds_keeps_those_feeds(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("GOOGLE_SHEET_ID", raising=False)
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    monkeypatch.setattr("jobscraper.run.make_clients", clients)
    monkeypatch.setattr("jobscraper.run.now_utc", lambda: NOW)
    monkeypatch.setattr("jobscraper.run.fetch_aggregators", lambda feeds, now, cfg: [])
    _mock_two_boards()
    sources = tmp_path / "sources.yaml"
    sources.write_text("remotive: {enabled: true}\n")
    args = ["run", "--dry-run", "--ats", "lever", "--feeds", "remotive", "--sources", str(sources)]
    assert cli.main([*args, "--companies", str(_two_ats_companies(tmp_path))]) == 0
    assert "polling 1 boards + feeds: remotive" in capsys.readouterr().err


@pytest.mark.parametrize(
    "extra",
    [
        ["--ats", "workday", "--skip-ats", "lever"],  # mutually exclusive
        ["--ats", "linkedin"],  # not an ATS source
        ["--skip-ats", "nope"],
    ],
)
def test_cli_ats_flags_reject_bad_combinations(tmp_path, extra):
    with pytest.raises(SystemExit) as exc:
        cli.main(["run", "--dry-run", "--companies", str(_two_ats_companies(tmp_path)), *extra])
    assert exc.value.code == 2


def test_cli_ats_with_feeds_only_is_an_error(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    args = ["run", "--dry-run", "--feeds-only", "--ats", "workday", "--companies", str(_two_ats_companies(tmp_path))]
    assert cli.main(args) == 2
    assert "--feeds-only" in capsys.readouterr().err


def test_ci_workflow_skips_workday():
    """Workday is Cloudflare-blocked from GitHub runners; the local launchd pass covers it."""
    wf = (cli.ROOT / ".github" / "workflows" / "scrape.yml").read_text()
    assert "--skip-ats workday" in wf


@respx.mock
@pytest.mark.parametrize(
    "extra, trim_error, want_calls, want_log",
    [
        ([], None, [(datetime(2026, 11, 22).date(), False)], "moved 3 Scraper rows older than 14 days"),
        (["--no-trim"], None, [], None),
        ([], RuntimeError("boom"), [(datetime(2026, 11, 22).date(), False)], "Scraper trim failed (RuntimeError)"),
    ],
)
def test_cli_real_run_trims_scraper_after_append(
    tmp_path, monkeypatch, capsys, extra, trim_error, want_calls, want_log
):
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    monkeypatch.setattr("jobscraper.run.make_clients", clients)
    monkeypatch.setattr("jobscraper.run.now_utc", lambda: NOW)
    monkeypatch.setattr(
        "jobscraper.run.default_paths", lambda root: {"state": tmp_path / "seen.json", "matches": tmp_path / "matches"}
    )
    order = []
    monkeypatch.setattr("jobscraper.sheets.open_sheet", lambda: object())
    monkeypatch.setattr("jobscraper.sheets.load_tracker_index", lambda sh: TrackerIndex())
    monkeypatch.setattr("jobscraper.sheets.append_rows", lambda sh, rows: order.append("append"))

    def fake_trim(sh, today, dry_run=False):
        order.append((today, dry_run))
        if trim_error:
            raise trim_error
        return 3

    monkeypatch.setattr("jobscraper.sheets.trim_scraper", fake_trim)
    companies = tmp_path / "companies.yaml"
    companies.write_text("companies:\n  - {company: Acme, ats: greenhouse, token: acme}\n")
    respx.get("https://boards-api.greenhouse.io/v1/boards/acme/jobs").mock(
        return_value=httpx.Response(200, json=gh_board(gh_job(1, "Frontend Engineer")))
    )

    assert cli.main(["run", "--quiet", "--no-feeds", "--companies", str(companies), *extra]) == 0
    assert order == ["append", *want_calls]
    err = capsys.readouterr().err
    if want_log:
        assert want_log in err
    assert "Frontend Engineer" not in err


@respx.mock
def test_cli_dry_run_only_counts_rows_to_trim(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    monkeypatch.setattr("jobscraper.run.make_clients", clients)
    monkeypatch.setattr("jobscraper.run.now_utc", lambda: NOW)
    calls = []
    monkeypatch.setattr("jobscraper.sheets.open_sheet", lambda: object())
    monkeypatch.setattr("jobscraper.sheets.load_tracker_index", lambda sh: TrackerIndex())
    monkeypatch.setattr("jobscraper.sheets.trim_scraper", lambda sh, today, dry_run=False: calls.append(dry_run) or 2)
    companies = tmp_path / "companies.yaml"
    companies.write_text("companies:\n  - {company: Acme, ats: greenhouse, token: acme}\n")
    respx.get("https://boards-api.greenhouse.io/v1/boards/acme/jobs").mock(
        return_value=httpx.Response(200, json=gh_board(gh_job(1, "Frontend Engineer")))
    )

    assert cli.main(["run", "--dry-run", "--quiet", "--no-feeds", "--companies", str(companies)]) == 0
    assert calls == [True]
    assert "would move 2 Scraper rows" in capsys.readouterr().err
