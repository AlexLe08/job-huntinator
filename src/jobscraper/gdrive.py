"""Google Drive for application documents (decision 0003, step 5).

Two identities, each with the narrowest access that works:

- **Alex's job-search Google account**, through a one-time local sign-in with the `drive.file` scope. It can only
  reach files and folders this tool made, so it makes the resumes folder and creates every new Doc in it.
- **The scraper's service account**, with `drive.readonly`. It sees only what Alex shares with it (the old personal
  Resumes folder, and later the new folder), so it reads and exports Docs that `drive.file` can't see.

Titles and links of application documents are personal data, so the commands that use this module refuse to run in
CI and never log titles or links, only file IDs and counts.
"""

from __future__ import annotations

import json
import logging
import os
import re
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from .http import PoliteClient

log = logging.getLogger(__name__)

DRIVE_FILE_SCOPE = "https://www.googleapis.com/auth/drive.file"
SERVICE_ACCOUNT_SCOPE = "https://www.googleapis.com/auth/drive.readonly"
API = "https://www.googleapis.com/drive/v3"
UPLOAD_API = "https://www.googleapis.com/upload/drive/v3/files"
FOLDER_MIME = "application/vnd.google-apps.folder"
DOC_MIME = "application/vnd.google-apps.document"
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
PDF_MIME = "application/pdf"
PDF_DIR_ENV = "JOB_HUNT_DOCS_DIR"  # where exported PDFs go; default job-hunt-docs/ in the repo (gitignored)
DEFAULT_FOLDER_NAME = "Resumes"
TOKEN_ENV = "GOOGLE_DRIVE_TOKEN_JSON"  # raw token JSON, for a cloud routine's secrets; overrides the token file
FOLDER_ENV = "GOOGLE_RESUMES_FOLDER_ID"
ACCOUNT_ENV = "GOOGLE_DRIVE_ACCOUNT"  # optional: the address the sign-in must use, kept in the gitignored .env


class DriveError(RuntimeError):
    pass


# ------------------------------------------------------------------ credentials


def run_auth_flow(client_secret_path: str):
    """One-time, local: opens a browser consent screen for `drive.file` and returns the credentials."""
    from google_auth_oauthlib.flow import InstalledAppFlow

    flow = InstalledAppFlow.from_client_secrets_file(client_secret_path, [DRIVE_FILE_SCOPE])
    return flow.run_local_server(port=0, access_type="offline", prompt="consent")


def check_account(actual: str, expected: str | None) -> None:
    """Refuse a sign-in to the wrong Google account when .env names the one to use."""
    if expected and actual.strip().lower() != expected.strip().lower():
        raise DriveError("signed in to a different Google account than GOOGLE_DRIVE_ACCOUNT in .env; token not saved")


def save_token(token_json: str, path: Path) -> None:
    """Write the token file readable by its owner only. The folder it sits in must be gitignored."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        fh.write(token_json)
    os.chmod(path, 0o600)  # in case the file already existed with wider permissions


def load_user_token_info(path: Path) -> dict[str, Any]:
    raw = os.environ.get(TOKEN_ENV, "").strip()
    if not raw:
        if not path.exists():
            raise DriveError("no Drive sign-in yet: run `python -m jobscraper drive auth <client_secret.json>`")
        raw = path.read_text()
    info = json.loads(raw)
    if DRIVE_FILE_SCOPE not in (info.get("scopes") or [DRIVE_FILE_SCOPE]):
        raise DriveError("the saved Drive token isn't for the drive.file scope; run `drive auth` again")
    return info


def user_access_token(path: Path) -> str:
    """A fresh access token for the job-search account, from the saved refresh token."""
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    creds = Credentials.from_authorized_user_info(load_user_token_info(path), [DRIVE_FILE_SCOPE])
    creds.refresh(Request())
    return creds.token


def service_account_info() -> dict[str, Any]:
    raw = os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip()
    if not raw:
        raise DriveError("set GOOGLE_SERVICE_ACCOUNT_JSON")
    if not raw.startswith("{") and os.path.exists(raw):
        with open(raw) as fh:
            raw = fh.read()
    return json.loads(raw)


def service_account_token() -> str:
    from google.auth.transport.requests import Request
    from google.oauth2 import service_account

    creds = service_account.Credentials.from_service_account_info(
        service_account_info(), scopes=[SERVICE_ACCOUNT_SCOPE]
    )
    creds.refresh(Request())
    return creds.token


# ------------------------------------------------------------------ Drive API


def _q_literal(value: str) -> str:
    return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"


class Drive:
    """The few Drive v3 calls this tool needs. Nothing here deletes, trashes or moves a file."""

    def __init__(self, client: PoliteClient, token: str):
        self.client = client
        self.headers = {"Authorization": f"Bearer {token}"}

    def account_email(self) -> str:
        data = self.client.get_json(f"{API}/about?fields=user(emailAddress)", headers=self.headers)
        return (data.get("user") or {}).get("emailAddress", "")

    def find_folders(self, name: str) -> list[dict]:
        return self.find_files(name, FOLDER_MIME)

    def find_files(self, name: str, mime: str, parent_id: str | None = None) -> list[dict]:
        q = f"mimeType={_q_literal(mime)} and name={_q_literal(name)} and trashed=false"
        if parent_id:
            q += f" and {_q_literal(parent_id)} in parents"
        params = urlencode({"q": q, "fields": "files(id,name)", "spaces": "drive"})
        return self.client.get_json(f"{API}/files?{params}", headers=self.headers).get("files", [])

    def create_folder(self, name: str) -> dict:
        return self.client.post_json(
            f"{API}/files?fields=id,name", json={"name": name, "mimeType": FOLDER_MIME}, headers=self.headers
        )

    def get(self, file_id: str) -> dict:
        params = urlencode({"fields": "id,name,mimeType,trashed"})
        return self.client.get_json(f"{API}/files/{file_id}?{params}", headers=self.headers)

    def export_docx(self, file_id: str) -> bytes:
        return self.export(file_id, DOCX_MIME)

    def export_pdf(self, file_id: str) -> bytes:
        return self.export(file_id, PDF_MIME)

    def export(self, file_id: str, mime: str) -> bytes:
        params = urlencode({"mimeType": mime})
        headers = {**self.headers, "Accept": "*/*"}
        return self.client.request("GET", f"{API}/files/{file_id}/export?{params}", headers=headers).content

    def export_text(self, file_id: str) -> str:
        return self.export(file_id, "text/plain").decode("utf-8-sig")

    def upload_as_doc(self, name: str, docx: bytes, parent_id: str, content_mime: str = DOCX_MIME) -> dict:
        """Upload .docx (or `content_mime`) bytes as a new Google Doc in `parent_id` (multipart upload)."""
        boundary = "jobhuntinator-" + uuid.uuid4().hex
        meta = json.dumps({"name": name, "mimeType": DOC_MIME, "parents": [parent_id]}).encode()
        body = b"".join(
            [
                f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n".encode(),
                meta,
                f"\r\n--{boundary}\r\nContent-Type: {content_mime}\r\n\r\n".encode(),
                docx,
                f"\r\n--{boundary}--\r\n".encode(),
            ]
        )
        headers = {**self.headers, "Content-Type": f"multipart/related; boundary={boundary}"}
        params = urlencode({"uploadType": "multipart", "fields": "id,name,webViewLink"})
        return self.client.request("POST", f"{UPLOAD_API}?{params}", content=body, headers=headers).json()

    def share_reader(self, file_id: str, email: str) -> None:
        """Give `email` Viewer access without a notification mail."""
        params = urlencode({"sendNotificationEmail": "false", "fields": "id"})
        self.client.post_json(
            f"{API}/files/{file_id}/permissions?{params}",
            json={"role": "reader", "type": "user", "emailAddress": email},
            headers=self.headers,
        )


# ------------------------------------------------------------------ steps


_DOC_ID = re.compile(r"/document/(?:u/\d+/)?d/([A-Za-z0-9_-]{20,})|[?&]id=([A-Za-z0-9_-]{20,})")
_BARE_ID = re.compile(r"^[A-Za-z0-9_-]{20,}$")


def doc_id_from_link(link: str) -> str | None:
    """The Doc ID in a Google Docs or Drive link, or a bare ID. None if there is none."""
    link = (link or "").strip()
    if _BARE_ID.match(link):
        return link
    m = _DOC_ID.search(link)
    return (m.group(1) or m.group(2)) if m else None


def ensure_folder(drive: Drive, name: str = DEFAULT_FOLDER_NAME) -> tuple[dict, bool]:
    """The tool's own folder named `name`, made if missing. `drive.file` only lists folders this tool made, so a
    hand-made folder with the same name is never picked up. Returns (folder, created)."""
    found = drive.find_folders(name)
    if len(found) > 1:
        raise DriveError(f"{len(found)} folders named {name!r} made by this tool; keep one and trash the rest")
    if found:
        return found[0], False
    return drive.create_folder(name), True


@dataclass(frozen=True)
class CopyResult:
    source_id: str
    new_id: str
    new_link: str


def copy_doc(reader: Drive, writer: Drive, doc_id: str, folder_id: str) -> CopyResult:
    """Copy one Google Doc into the tool's folder: the service account exports it as .docx, and the job-search sign-in
    uploads that as a new Doc with the same title, which `drive.file` can then reach. The original is left as is."""
    meta = reader.get(doc_id)
    if meta.get("mimeType") != DOC_MIME:
        raise DriveError(f"{doc_id} is not a Google Doc")
    if meta.get("trashed"):
        raise DriveError(f"{doc_id} is in the trash")
    new = writer.upload_as_doc(meta["name"], reader.export_docx(doc_id), folder_id)
    log.info("copied doc %s to %s", doc_id, new.get("id"))
    return CopyResult(doc_id, new["id"], new.get("webViewLink", ""))


# ------------------------------------------------------------------ PDF export


_UNSAFE = re.compile(r"[^\w.\-]+")


def safe_filename(title: str) -> str:
    """A Doc title as a file name: runs of anything but letters, digits, '.', '-' and '_' become one '_'."""
    name = _UNSAFE.sub("_", title or "").strip("._")
    return name[:150] or "document"


@dataclass(frozen=True)
class ExportResult:
    doc_id: str
    path: Path
    replaced: bool


def export_pdf_to(readers: list[Drive], doc_id: str, out_dir: Path) -> ExportResult:
    """Save one Google Doc as `<out_dir>/<title>.pdf`, keeping the Doc's title as the file name.

    Each reader is tried in order, so the service account can export Docs shared with it, and the job-search sign-in
    can export Docs the tool made. A PDF with the same name is replaced, so a re-export picks up edits."""
    last: Exception | None = None
    for reader in readers:
        try:
            meta = reader.get(doc_id)
            if meta.get("mimeType") != DOC_MIME:
                raise DriveError(f"{doc_id} is not a Google Doc")
            if meta.get("trashed"):
                raise DriveError(f"{doc_id} is in the trash")
            pdf = reader.export_pdf(doc_id)
        except DriveError:
            raise
        except Exception as e:  # noqa: BLE001 - a 403/404 for one identity; try the next
            last = e
            continue
        if not pdf.startswith(b"%PDF"):
            raise DriveError(f"export of {doc_id} did not return a PDF")
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / (safe_filename(meta["name"]) + ".pdf")
        replaced = path.exists()
        path.write_bytes(pdf)
        log.info("exported doc %s (%d bytes)", doc_id, len(pdf))
        return ExportResult(doc_id, path, replaced)
    raise DriveError(f"no signed-in identity can read {doc_id}: {last}")


def check_out_dir(out_dir: Path, repo_root: Path) -> None:
    """Refuse a folder inside the repo unless git ignores it, so PDFs can't end up in a commit."""
    import subprocess

    out_dir = out_dir.resolve()
    try:
        rel = out_dir.relative_to(repo_root.resolve())
    except ValueError:
        return  # outside the repo
    probe = (rel / "probe.pdf").as_posix() if rel.parts else "probe.pdf"
    ignored = subprocess.run(["git", "check-ignore", "-q", "--no-index", probe], cwd=repo_root).returncode == 0
    if not rel.parts or not ignored or rel.parts[0] != "job-hunt-docs":
        raise DriveError(f"{out_dir} is inside the repo but not under the gitignored job-hunt-docs/ folder")
