"""Drive folder, copy step and sign-in guards (decision 0003, step 5). A fake Drive stands in for Google."""

import json
import os
import stat
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from jobscraper import cli, gdrive
from jobscraper.gdrive import DOC_MIME, DOCX_MIME, FOLDER_MIME, Drive, DriveError
from jobscraper.http import PoliteClient

OLD_DOC = "1" + "a" * 43  # made-up Doc IDs
OTHER_DOC = "2" + "b" * 43


class FakeDrive:
    """In-memory Drive v3: only what gdrive.Drive calls, with drive.file-style visibility for the signed-in user."""

    def __init__(self):
        self.files = {
            OLD_DOC: {"id": OLD_DOC, "name": "Alex_Le_Resume_Acme_Frontend_Engineer", "mimeType": DOC_MIME},
            OTHER_DOC: {"id": OTHER_DOC, "name": "notes.pdf", "mimeType": "application/pdf"},
        }
        self.app_made = set()  # what drive.file lets the signed-in account see
        self.permissions = []
        self.uploads = []
        self.calls = []
        self.hidden = set()  # file IDs this identity can't see
        self._n = 0

    def _new_id(self):
        self._n += 1
        return f"new{self._n:02d}" + "x" * 30

    def handler(self, request: httpx.Request) -> httpx.Response:
        url = urlsplit(str(request.url))
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        path = url.path
        self.calls.append((request.method, path))
        assert request.headers["Authorization"].startswith("Bearer ")
        if request.method in ("DELETE", "PATCH"):
            raise AssertionError("the tool must never delete or change an existing file")
        if path == "/drive/v3/about":
            return httpx.Response(200, json={"user": {"emailAddress": "someone@example.com"}})
        if path == "/drive/v3/files" and request.method == "GET":
            name = q["q"].split("name='", 1)[1].split("'", 1)[0]
            hits = [
                {"id": f["id"], "name": f["name"]}
                for f in self.files.values()
                if f["id"] in self.app_made and f["mimeType"] == FOLDER_MIME and f["name"] == name
            ]
            return httpx.Response(200, json={"files": hits})
        if path == "/drive/v3/files" and request.method == "POST":
            body = json.loads(request.content)
            f = {"id": self._new_id(), "name": body["name"], "mimeType": body["mimeType"]}
            self.files[f["id"]] = f
            self.app_made.add(f["id"])
            return httpx.Response(200, json={"id": f["id"], "name": f["name"]})
        if path.endswith("/permissions"):
            self.permissions.append((path.split("/")[4], json.loads(request.content), q))
            return httpx.Response(200, json={"id": "perm1"})
        if path.endswith("/export"):
            if path.split("/")[4] in self.hidden:
                return httpx.Response(404)
            if q["mimeType"] == gdrive.PDF_MIME:
                return httpx.Response(200, content=b"%PDF-1.7 fake")
            assert q["mimeType"] == DOCX_MIME
            return httpx.Response(200, content=b"PK-fake-docx")
        if path.startswith("/drive/v3/files/"):
            if path.rsplit("/", 1)[1] in self.hidden:
                return httpx.Response(404)
            f = self.files.get(path.rsplit("/", 1)[1])
            return httpx.Response(200, json={**f, "trashed": False}) if f else httpx.Response(404)
        if path == "/upload/drive/v3/files":
            assert q["uploadType"] == "multipart"
            assert request.headers["Content-Type"].startswith("multipart/related; boundary=")
            meta = json.loads(request.content.split(b"\r\n\r\n", 1)[1].split(b"\r\n--", 1)[0])
            assert b"PK-fake-docx" in request.content
            f = {"id": self._new_id(), "name": meta["name"], "mimeType": meta["mimeType"], "parents": meta["parents"]}
            self.files[f["id"]] = f
            self.app_made.add(f["id"])
            self.uploads.append(f)
            return httpx.Response(
                200, json={"id": f["id"], "name": f["name"], "webViewLink": f"https://docs/{f['id']}"}
            )
        return httpx.Response(404)


@pytest.fixture
def fake():
    return FakeDrive()


@pytest.fixture
def drive(fake):
    client = PoliteClient(delay=0, retries=0, transport=httpx.MockTransport(fake.handler))
    yield Drive(client, "token")
    client.close()


def test_ensure_folder_creates_once_then_reuses(drive, fake):
    folder, created = gdrive.ensure_folder(drive, "Resumes")
    assert created and fake.files[folder["id"]]["mimeType"] == FOLDER_MIME
    again, created_again = gdrive.ensure_folder(drive, "Resumes")
    assert again["id"] == folder["id"] and not created_again


def test_ensure_folder_ignores_hand_made_folders(drive, fake):
    fake.files["hand"] = {"id": "hand", "name": "Resumes", "mimeType": FOLDER_MIME}  # not visible to drive.file
    folder, created = gdrive.ensure_folder(drive, "Resumes")
    assert created and folder["id"] != "hand"


def test_ensure_folder_refuses_duplicates(drive, fake):
    for i in ("f1", "f2"):
        fake.files[i] = {"id": i, "name": "Resumes", "mimeType": FOLDER_MIME}
        fake.app_made.add(i)
    with pytest.raises(DriveError, match="2 folders"):
        gdrive.ensure_folder(drive, "Resumes")


def test_folder_name_with_a_quote_is_escaped(drive, fake):
    gdrive.ensure_folder(drive, "Alex's")
    assert gdrive._q_literal("Alex's") == "'Alex\\'s'"


def test_copy_doc_exports_and_uploads_a_new_doc_in_the_folder(drive, fake):
    folder, _ = gdrive.ensure_folder(drive, "Resumes")
    result = gdrive.copy_doc(drive, drive, OLD_DOC, folder["id"])
    up = fake.uploads[0]
    assert up["name"] == "Alex_Le_Resume_Acme_Frontend_Engineer"
    assert up["mimeType"] == DOC_MIME and up["parents"] == [folder["id"]]
    assert result.source_id == OLD_DOC and result.new_id == up["id"]
    assert fake.files[OLD_DOC]["name"] == "Alex_Le_Resume_Acme_Frontend_Engineer"  # original untouched


def test_copy_doc_refuses_non_docs(drive):
    with pytest.raises(DriveError, match="not a Google Doc"):
        gdrive.copy_doc(drive, drive, OTHER_DOC, "folder")


def test_share_reader_sends_no_email(drive, fake):
    drive.share_reader("folder1", "reader@example.com")
    file_id, body, q = fake.permissions[0]
    assert file_id == "folder1" and body == {"role": "reader", "type": "user", "emailAddress": "reader@example.com"}
    assert q["sendNotificationEmail"] == "false"


@pytest.mark.parametrize(
    ("link", "expected"),
    [
        (f"https://docs.google.com/document/d/{OLD_DOC}/edit?usp=drivesdk", OLD_DOC),
        (f"https://docs.google.com/document/u/0/d/{OLD_DOC}/edit", OLD_DOC),
        (f"https://drive.google.com/open?id={OLD_DOC}", OLD_DOC),
        (OLD_DOC, OLD_DOC),
        ("https://example.com/jobs/1", None),
        ("", None),
    ],
)
def test_doc_id_from_link(link, expected):
    assert gdrive.doc_id_from_link(link) == expected


def test_check_account():
    gdrive.check_account("Job.Search@example.com", "job.search@example.com")
    gdrive.check_account("anyone@example.com", None)
    with pytest.raises(DriveError, match="different Google account"):
        gdrive.check_account("personal@example.com", "job.search@example.com")


def test_save_token_is_owner_only(tmp_path):
    path = tmp_path / "google" / "drive-token.json"
    gdrive.save_token('{"refresh_token": "r"}', path)
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    path.chmod(0o644)
    gdrive.save_token('{"refresh_token": "r2"}', path)
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600 and "r2" in path.read_text()


def test_token_path_is_gitignored():
    import subprocess

    rel = cli.DRIVE_TOKEN_PATH.relative_to(cli.ROOT)
    r = subprocess.run(["git", "check-ignore", "-q", "--no-index", str(rel)], cwd=cli.ROOT)
    assert r.returncode == 0


def test_load_user_token_info(tmp_path, monkeypatch):
    monkeypatch.delenv(gdrive.TOKEN_ENV, raising=False)
    with pytest.raises(DriveError, match="drive auth"):
        gdrive.load_user_token_info(tmp_path / "missing.json")
    monkeypatch.setenv(gdrive.TOKEN_ENV, json.dumps({"refresh_token": "r", "scopes": [gdrive.DRIVE_FILE_SCOPE]}))
    assert gdrive.load_user_token_info(tmp_path / "missing.json")["refresh_token"] == "r"
    monkeypatch.setenv(
        gdrive.TOKEN_ENV, json.dumps({"refresh_token": "r", "scopes": ["https://www.googleapis.com/auth/drive"]})
    )
    with pytest.raises(DriveError, match="drive.file"):
        gdrive.load_user_token_info(tmp_path / "missing.json")


def test_only_narrow_scopes_are_used():
    assert gdrive.DRIVE_FILE_SCOPE == "https://www.googleapis.com/auth/drive.file"
    assert gdrive.SERVICE_ACCOUNT_SCOPE == "https://www.googleapis.com/auth/drive.readonly"


@pytest.mark.parametrize("sub", [["auth", "secret.json"], ["setup-folder"], ["copy", "--waiting"]])
def test_drive_commands_refuse_ci(monkeypatch, capsys, sub):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setattr(gdrive, "run_auth_flow", lambda p: pytest.fail("must not sign in from CI"))
    assert cli.main(["drive", *sub]) == 2
    assert "CI" in capsys.readouterr().err


def test_drive_copy_dry_run_lists_waiting_resumes(monkeypatch, capsys):
    from jobscraper import tracker

    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.setattr(cli, "load_dotenv", lambda path: None)
    rows = [
        ["Company", "Role", "Status", "Job Posting Link", "Tailored Resume"],
        [
            "Acme",
            "FE",
            "Resume drafted – not submitted",
            "https://example.com/j/1",
            f"https://docs.google.com/document/d/{OLD_DOC}/edit",
        ],
        ["Globex", "SWE", "Applied", "https://example.com/j/2", f"https://docs.google.com/document/d/{OTHER_DOC}/edit"],
    ]
    monkeypatch.setattr(tracker, "read_applications", lambda: rows)
    monkeypatch.setattr(gdrive, "service_account_token", lambda: pytest.fail("dry run must not sign in"))
    assert cli.main(["drive", "copy", "--waiting", "--folder", "f1", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert OLD_DOC in out and OTHER_DOC not in out


def test_drive_copy_needs_a_folder(monkeypatch, capsys):
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.delenv(gdrive.FOLDER_ENV, raising=False)
    monkeypatch.setattr(cli, "load_dotenv", lambda path: None)
    assert cli.main(["drive", "copy", "--doc", OLD_DOC]) == 1
    assert gdrive.FOLDER_ENV in capsys.readouterr().err


# ------------------------------------------------------------------ step 6: PDF export


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("Alex_Le_Resume_Acme_Frontend_Engineer", "Alex_Le_Resume_Acme_Frontend_Engineer"),
        ("Alex Le Resume – Acme / Frontend", "Alex_Le_Resume_Acme_Frontend"),
        ("../../etc/passwd", "etc_passwd"),
        ("", "document"),
    ],
)
def test_safe_filename(title, expected):
    assert gdrive.safe_filename(title) == expected


def test_export_pdf_keeps_the_doc_title(drive, tmp_path):
    r = gdrive.export_pdf_to([drive], OLD_DOC, tmp_path / "out")
    assert r.path == tmp_path / "out" / "Alex_Le_Resume_Acme_Frontend_Engineer.pdf"
    assert r.path.read_bytes().startswith(b"%PDF") and not r.replaced
    again = gdrive.export_pdf_to([drive], OLD_DOC, tmp_path / "out")
    assert again.replaced and again.path == r.path


def test_export_falls_back_to_the_next_identity(fake, tmp_path):
    hidden = FakeDrive()
    hidden.hidden.add(OLD_DOC)
    c1 = PoliteClient(delay=0, retries=0, transport=httpx.MockTransport(hidden.handler))
    c2 = PoliteClient(delay=0, retries=0, transport=httpx.MockTransport(fake.handler))
    r = gdrive.export_pdf_to([Drive(c1, "sa"), Drive(c2, "user")], OLD_DOC, tmp_path)
    assert r.path.name == "Alex_Le_Resume_Acme_Frontend_Engineer.pdf"
    with pytest.raises(DriveError, match="no signed-in identity"):
        gdrive.export_pdf_to([Drive(c1, "sa")], OLD_DOC, tmp_path)


def test_export_refuses_non_docs(drive, tmp_path):
    with pytest.raises(DriveError, match="not a Google Doc"):
        gdrive.export_pdf_to([drive], OTHER_DOC, tmp_path)


def test_out_dir_must_be_gitignored_when_inside_the_repo(tmp_path):
    gdrive.check_out_dir(cli.ROOT / "job-hunt-docs", cli.ROOT)
    gdrive.check_out_dir(cli.ROOT / "job-hunt-docs" / "acme", cli.ROOT)
    gdrive.check_out_dir(tmp_path, cli.ROOT)  # outside the repo is fine
    for bad in (cli.ROOT, cli.ROOT / "docs", cli.ROOT / "state"):
        with pytest.raises(DriveError, match="job-hunt-docs"):
            gdrive.check_out_dir(bad, cli.ROOT)


def test_drive_export_refuses_ci(monkeypatch, capsys):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert cli.main(["drive", "export", "--waiting"]) == 2
    assert "CI" in capsys.readouterr().err


def test_drive_export_cli_writes_pdfs_and_json(monkeypatch, capsys, tmp_path, fake):
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.delenv(gdrive.TOKEN_ENV, raising=False)
    monkeypatch.setattr(cli, "load_dotenv", lambda path: None)
    monkeypatch.setattr(gdrive, "service_account_token", lambda: "sa")
    monkeypatch.setattr(
        cli, "_drive_client", lambda: PoliteClient(delay=0, retries=0, transport=httpx.MockTransport(fake.handler))
    )
    out = tmp_path / "pdfs"
    code = cli.main(
        ["drive", "export", "--doc", OLD_DOC, "--out", str(out), "--json", "--token", str(tmp_path / "none")]
    )
    assert code == 0
    data = json.loads(capsys.readouterr().out)
    assert data == [{"doc_id": OLD_DOC, "pdf": str(out / "Alex_Le_Resume_Acme_Frontend_Engineer.pdf")}]
