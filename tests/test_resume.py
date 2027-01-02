"""Resume builder and personal rules (decision 0003, step 7). Made-up specs and rules only."""

import json

import httpx
import pytest
from docx import Document

from jobscraper import cli, gdrive
from jobscraper.http import PoliteClient
from jobscraper.resume import build
from jobscraper.resume_rules import Rules, RulesError, load_rules, parse_rules

SPEC = {
    "title": "Alex_Le_Resume_Acme_Frontend_Engineer",
    "name": "Alex Le",
    "contact": [
        "City, ST",
        "(555) 555-5555",
        "me@example.com",
        {"text": "github.com/you", "url": "https://github.com/you"},
    ],
    "summary": "Frontend engineer who builds web components. Ships accessible UI.",
    "skills": [{"label": "Languages", "items": "TypeScript, JavaScript"}],
    "experience": [
        {"title": "Software Engineer", "org": "Acme, Boston, MA", "dates": "2023 – 2024", "bullets": ["Built a thing."]}
    ],
    "projects": [{"name": "Side Project", "stack": "Next.js", "year": "2026", "bullets": ["Made it."]}],
    "education": [{"degree": "B.S., Something", "school": "Some University"}],
}


def spec(**changes):
    return json.loads(json.dumps({**SPEC, **changes}))


# ------------------------------------------------------------------ rules


def test_parse_rules_kinds_case_and_comments():
    rules = parse_rules(
        "# comment\n\nban: Example Bootcamp => Leave it off.\nban-i: boot ?camp => No bootcamps.\nwarn: Contract Co => Think twice.\n"
    )
    assert [r.kind for r in rules.rules] == ["ban", "ban", "warn"]
    assert rules.errors_for("went to a BOOTCAMP") == ["No bootcamps."]
    assert rules.errors_for("Example Bootcamp") == ["Leave it off.", "No bootcamps."]
    assert rules.warnings_for("at Contract Co") == ["Think twice."]


def test_parse_rules_turns_curly_quotes_straight():
    rules = parse_rules("ban: \u201cquoted\u201d => Don\u2019t use it.")
    assert rules.errors_for('say "quoted"') == ["Don't use it."]


@pytest.mark.parametrize("text", ["nonsense line", "ban: => no pattern", "ban: ( => bad regex"])
def test_parse_rules_rejects_bad_lines(text):
    with pytest.raises(RulesError, match="line 1"):
        parse_rules(text)


def test_load_rules_order(tmp_path, monkeypatch):
    monkeypatch.delenv("RESUME_RULES_FILE", raising=False)
    monkeypatch.delenv("RESUME_RULES_DOC_ID", raising=False)
    rules, notes = load_rules(tmp_path)
    assert rules.rules == [] and "No personal resume rules" in notes[0]

    monkeypatch.setenv("RESUME_RULES_DOC_ID", "doc1")
    rules, notes = load_rules(tmp_path, fetch_doc=lambda doc_id: "ban: A => a")
    assert rules.source == "rules Doc" and (tmp_path / "state" / "resume-rules.txt").read_text() == "ban: A => a"

    def offline(doc_id):
        raise OSError("no network")

    rules, notes = load_rules(tmp_path, fetch_doc=offline)
    assert rules.source == "local rules copy" and len(rules.rules) == 1 and "Couldn't read" in notes[0]

    f = tmp_path / "mine.txt"
    f.write_text("warn: B => b")
    rules, _ = load_rules(tmp_path, rules_file=str(f), fetch_doc=offline)
    assert rules.source == "rules file" and rules.rules[0].kind == "warn"


def test_rules_cache_is_gitignored():
    import subprocess

    r = subprocess.run(["git", "check-ignore", "-q", "--no-index", "state/resume-rules.txt"], cwd=cli.ROOT)
    assert r.returncode == 0


# ------------------------------------------------------------------ build


def test_build_writes_a_docx_with_the_spec(tmp_path):
    report = build(spec(), str(tmp_path), make_pdf=False)
    assert report["ok"], report["errors"]
    doc = Document(report["docx"])
    text = "\n".join(p.text for p in doc.paragraphs)
    assert "Alex Le" in text and "Built a thing." in text and "Experience" in text
    assert report["docx"].endswith("Alex_Le_Resume_Acme_Frontend_Engineer.docx")
    assert report["upload"]["upload_ref"].startswith("sha256:")


def test_build_applies_personal_rules(tmp_path):
    rules = parse_rules("ban-i: some university => Leave that school off.\nwarn: Acme => Check Acme.")
    report = build(spec(), str(tmp_path), make_pdf=False, rules=rules)
    assert "Leave that school off." in report["errors"] and "Check Acme." in report["warnings"]
    assert not report["ok"]


@pytest.mark.parametrize(
    ("changes", "needle"),
    [
        ({"summary": "One. Two. Three."}, "Summary has 3 sentences"),
        ({"skills": [{"label": "Tools & Testing", "items": "Jest"}]}, "must be one word"),
        ({"contact": ["x", {"text": "my portfolio", "url": "https://example.dev"}]}, "no portfolio link"),
        (
            {"experience": [{"title": "SWE", "org": "Acme", "bullets": ["a", "b", "c", "d", "e", "f"]}]},
            "hard max 5",
        ),
        ({"projects": [{"name": "P", "bullets": ["a", "b", "c", "d"]}]}, "max 3 per project"),
    ],
)
def test_generic_rules_still_apply(tmp_path, changes, needle):
    report = build(spec(**changes), str(tmp_path), make_pdf=False, rules=Rules())
    assert any(needle in e for e in report["errors"]), report["errors"]


def test_no_personal_rules_live_in_the_repo_code():
    import jobscraper.resume as resume_module

    with open(resume_module.__file__) as fh:
        source = fh.read()
    assert "BANNED" not in source and "WARN_PATTERNS" not in source


# ------------------------------------------------------------------ CLI


class FakeDrive:
    def __init__(self):
        self.uploads = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/export"):
            return httpx.Response(200, content=b"warn: Acme => Check Acme.")
        if path == "/upload/drive/v3/files":
            self.uploads.append(request.content)
            return httpx.Response(200, json={"id": "doc9", "name": "x", "webViewLink": "https://docs/doc9"})
        if path == "/drive/v3/files":
            return httpx.Response(200, json={"files": []})
        return httpx.Response(404)


@pytest.fixture
def local(monkeypatch, tmp_path):
    fake = FakeDrive()
    for var in ("GITHUB_ACTIONS", "CI", "RESUME_RULES_FILE", gdrive.TOKEN_ENV):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(cli, "load_dotenv", lambda path: None)
    monkeypatch.setattr(gdrive, "service_account_token", lambda: "sa")
    monkeypatch.setattr(gdrive, "user_access_token", lambda path: "user")
    monkeypatch.setattr(
        cli, "_drive_client", lambda: PoliteClient(delay=0, retries=0, transport=httpx.MockTransport(fake.handler))
    )
    repo = tmp_path / "repo"  # stands in for the repo root; outputs go outside it
    repo.mkdir()
    monkeypatch.setattr(cli, "ROOT", repo)
    (tmp_path / "spec.json").write_text(json.dumps(SPEC))
    return fake, tmp_path


def test_resume_build_cli_reads_the_rules_doc_and_uploads(local, monkeypatch, capsys):
    fake, root = local
    monkeypatch.setenv("RESUME_RULES_DOC_ID", "rules1")
    monkeypatch.setenv(gdrive.FOLDER_ENV, "folder1")
    out = root / "out"
    assert cli.main(["resume", "build", str(root / "spec.json"), "--out", str(out), "--no-pdf", "--upload"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["rules"] == "rules Doc" and "Check Acme." in report["warnings"]
    assert report["doc"] == {"id": "doc9", "link": "https://docs/doc9"}
    assert b"Alex_Le_Resume_Acme_Frontend_Engineer" in fake.uploads[0]


def test_resume_build_cli_does_not_upload_with_errors(local, monkeypatch, capsys):
    fake, root = local
    monkeypatch.delenv("RESUME_RULES_DOC_ID", raising=False)
    (root / "spec.json").write_text(json.dumps(spec(summary="One. Two. Three.")))
    code = cli.main(["resume", "build", str(root / "spec.json"), "--out", str(root / "o"), "--no-pdf", "--upload"])
    assert code == 1 and fake.uploads == []
    assert "Not uploaded" in " ".join(json.loads(capsys.readouterr().out)["warnings"])


def test_resume_init_rules_makes_the_doc(local, monkeypatch, capsys):
    fake, _ = local
    monkeypatch.setenv(gdrive.FOLDER_ENV, "folder1")
    assert cli.main(["resume", "init-rules"]) == 0
    assert "RESUME_RULES_DOC_ID=doc9" in capsys.readouterr().out
    assert b"text/plain" in fake.uploads[0] and b'"parents": ["folder1"]' in fake.uploads[0]


@pytest.mark.parametrize("sub", [["build", "spec.json"], ["init-rules"]])
def test_resume_commands_refuse_ci(monkeypatch, capsys, sub):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert cli.main(["resume", *sub]) == 2
    assert "CI" in capsys.readouterr().err
