"""Resumes, cover letters and other application documents never get into this public repo (decision 0003)."""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
BLOCKED = re.compile(r"(^job-hunt-docs/|\.(pdf|doc|docx)$)", re.I)


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout


@pytest.fixture(scope="module")
def in_git_checkout() -> None:
    if shutil.which("git") is None or not (ROOT / ".git").exists():
        pytest.skip("not a git checkout")


def test_no_resume_files_are_tracked(in_git_checkout):
    tracked = [p for p in _git("ls-files").splitlines() if BLOCKED.search(p)]
    assert tracked == [], f"remove these from git (they may hold personal data): {tracked}"


@pytest.mark.parametrize(
    "path",
    [
        "job-hunt-docs/Alex_Le_Resume_Acme_Frontend_Engineer.pdf",
        "job-hunt-docs/notes.txt",
        "job-hunt-docs/acme/answers.md",
        "cover.docx",
        "docs/x.PDF",
        "a.doc",
    ],
)
def test_resume_paths_are_gitignored(in_git_checkout, path):
    # check-ignore exits 0 when the path is ignored and 1 when it isn't
    result = subprocess.run(["git", "check-ignore", "-q", "--no-index", path], cwd=ROOT)
    assert result.returncode == 0, f"{path} is not gitignored"


def test_pre_commit_hook_blocks_the_same_paths():
    config = (ROOT / ".pre-commit-config.yaml").read_text()
    assert "id: no-resume-files" in config
    assert r"(?i)(^job-hunt-docs/|\.(pdf|doc|docx)$)" in config
