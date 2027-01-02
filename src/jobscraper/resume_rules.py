"""Alex's personal resume rules, kept out of this public repo (decision 0003, step 7).

The rules live in a private Google Doc in the tool's resumes folder in the job-search Drive (so the service account
can read it through the folder's share), with a gitignored local copy for offline use. One rule per line:

    ban: <regex> => <message>      an error when the regex matches anywhere in the resume spec
    ban-i: <regex> => <message>    the same, ignoring case
    warn: <regex> => <message>     a warning (a judgment call) instead of an error
    warn-i: <regex> => <message>
    # comments and blank lines are ignored

Curly quotes that Google Docs types are turned back into straight quotes before parsing.
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

RULES_DOC_ENV = "RESUME_RULES_DOC_ID"
RULES_FILE_ENV = "RESUME_RULES_FILE"
RULES_DOC_NAME = "Resume rules (job-huntinator)"
CACHE_RELPATH = Path("state") / "resume-rules.txt"  # gitignored

STARTER_TEXT = """# Resume rules for job-huntinator (decision 0003). Keep this Doc private.
# One rule per line:  ban: <regex> => <message>   or   warn: <regex> => <message>
# Add -i after ban or warn to ignore case, e.g.  ban-i: boot ?camp => Leave the bootcamp off.
# Lines starting with # are ignored.
"""

_QUOTES = str.maketrans({"\u201c": '"', "\u201d": '"', "\u2018": "'", "\u2019": "'", "\u00a0": " "})
_LINE = re.compile(r"^(ban|warn)(-i)?\s*:\s*(\S.*?)\s*=>\s*(\S.*?)\s*$", re.I)


class RulesError(ValueError):
    pass


@dataclass(frozen=True)
class Rule:
    kind: str  # "ban" or "warn"
    pattern: re.Pattern
    message: str


@dataclass
class Rules:
    rules: list[Rule] = field(default_factory=list)
    source: str = "none"

    def errors_for(self, text: str) -> list[str]:
        return [r.message for r in self.rules if r.kind == "ban" and r.pattern.search(text)]

    def warnings_for(self, text: str) -> list[str]:
        return [r.message for r in self.rules if r.kind == "warn" and r.pattern.search(text)]


def parse_rules(text: str, source: str = "text") -> Rules:
    rules = []
    for n, raw in enumerate(text.translate(_QUOTES).lstrip("\ufeff").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = _LINE.match(line)
        if not m:
            raise RulesError(f"{source} line {n}: expected 'ban: <regex> => <message>' or 'warn: ...'")
        kind, ignore_case, pattern, message = m.group(1).lower(), m.group(2), m.group(3), m.group(4)
        try:
            compiled = re.compile(pattern, re.I if ignore_case else 0)
        except re.error as e:
            raise RulesError(f"{source} line {n}: bad regex ({e})") from e
        rules.append(Rule(kind, compiled, message))
    return Rules(rules, source)


def load_rules(
    repo_root: Path, rules_file: str | None = None, fetch_doc: Callable[[str], str] | None = None
) -> tuple[Rules, list[str]]:
    """The rules to build with, and notes on where they came from.

    Order: an explicit file (--rules or RESUME_RULES_FILE); the private Doc (RESUME_RULES_DOC_ID), which also refreshes
    the local copy; the local copy if the Doc can't be read; otherwise no personal rules, with a note saying so."""
    notes: list[str] = []
    path = rules_file or os.environ.get(RULES_FILE_ENV, "").strip()
    if path:
        return parse_rules(Path(path).expanduser().read_text(), "rules file"), notes
    cache = repo_root / CACHE_RELPATH
    doc_id = os.environ.get(RULES_DOC_ENV, "").strip()
    if doc_id and fetch_doc is not None:
        try:
            text = fetch_doc(doc_id)
            rules = parse_rules(text, "rules Doc")
        except RulesError:
            raise
        except Exception as e:  # noqa: BLE001 - offline or no access: fall back to the local copy
            notes.append(f"Couldn't read the rules Doc ({type(e).__name__}); using the local copy if there is one.")
        else:
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(text)
            return rules, notes
    if cache.exists():
        notes.append("Using the local copy of the resume rules.")
        return parse_rules(cache.read_text(), "local rules copy"), notes
    notes.append("No personal resume rules loaded: set RESUME_RULES_DOC_ID (see `resume init-rules`).")
    return Rules(), notes
