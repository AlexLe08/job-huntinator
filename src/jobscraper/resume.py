#!/usr/bin/env python3
"""Build a formatted resume .docx from a JSON spec and check it against the resume rules (decision 0003, step 7).

Moved into this repo from Alex's Drive copy of build_resume.py. The layout and the generic rules from his saved
preferences live here; the personal rules (names, schools and employers a resume must or shouldn't mention) live in a
private rules Doc in the job-search Drive, read through `resume_rules.load_rules`, so they stay out of this public repo.

    python -m jobscraper resume build spec.json [--out DIR] [--no-pdf] [--upload]

Writes DIR/<title>.docx (and .pdf when LibreOffice is available) and returns a report: errors (must fix), warnings
(judgment calls) and pages. With --upload, the CLI also uploads the .docx as a Google Doc into the tool's resumes
folder.

Spec (JSON). Contact details are passed in, never stored in this repo:
{
  "title": "Alex_Le_Resume_Acme_Frontend_Engineer",
  "name": "Alex Le",
  "contact": ["City, ST (open to relocation)", "(555) 555-5555", "me@example.com",
              {"text": "github.com/you", "url": "https://github.com/you"}],
  "summary": "Two sentences at most.",
  "skills": [{"label": "Languages", "items": "TypeScript, JavaScript"}],
  "experience": [{"title": "Software Engineer II", "team": "Search", "org": "Acme, Boston, MA",
                  "dates": "May 2023 – Dec 2024", "bullets": ["...", "..."]}],
  "projects": [{"name": "Portfolio Site", "stack": "Next.js, FastAPI",
                "links": [{"text": "live site", "url": "https://..."}], "year": "2026", "bullets": ["..."]}],
  "education": [{"degree": "B.S., Something", "school": "Some University, City, ST"}],
  "certificates": "Meta Front-End Developer (Coursera, 2026)",
  "section_order": ["summary", "skills", "experience", "projects", "education"]   (optional)
}
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile

from docx import Document
from docx.enum.text import WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

from .resume_rules import Rules

# ---- Layout constants (match Alex's resumes: Arial 10, 0.7" side margins) ----
FONT = "Arial"
BODY_PT = 10
NAME_PT = 18
H2_PT = 13
MARGIN_LR_IN = 0.7
MARGIN_TB_IN = 0.64
PAGE_W_IN = 8.5
BULLET_LEFT_TW = 320  # twips (1/20 pt)
BULLET_HANG_TW = 240
TEXT_W_PT = (PAGE_W_IN - 2 * MARGIN_LR_IN) * 72
BULLET_W_PT = TEXT_W_PT - BULLET_LEFT_TW / 20
MIN_LAST_LINE_FILL = 0.50
MAX_PAGES = 2

# ---- Content rules ----
MAX_SUMMARY_SENTENCES = 2
TARGET_JOB_BULLETS = 3
MAX_JOB_BULLETS = 5
MAX_PROJECT_BULLETS = 3
# Personal "never mention" / "think twice" patterns come from the private rules Doc (resume_rules.py).
PORTFOLIO_HINT = re.compile(r"portfolio|\.dev\b|\.me\b|vercel\.app", re.I)

FONT_DIRS = [
    "/usr/share/fonts/truetype/liberation",
    "/usr/share/fonts/truetype/msttcorefonts",
    "/usr/share/fonts/truetype",
    "/Library/Fonts",
    "C:/Windows/Fonts",
]


def _find_font(names):
    for d in FONT_DIRS:
        for n in names:
            p = os.path.join(d, n)
            if os.path.exists(p):
                return p
    return None


_REG = _find_font(["Arial.ttf", "arial.ttf", "LiberationSans-Regular.ttf"])
_BOLD = _find_font(["Arial Bold.ttf", "arialbd.ttf", "LiberationSans-Bold.ttf"])
_fonts = {}


def _metrics(path):
    """(cmap, hmtx, units per em, kerning pairs) for a TrueType font, read with fontTools.

    The Drive script measured with Pillow's ImageFont.getlength. fontTools reads the same advance widths and 'kern'
    pairs; on Liberation Sans the two agree to within 0.003 pt at 10 pt, and fontTools avoids a Pillow advisory
    (CVE-2026-137940, ImageMath) that has no fixed release yet and fails this repo's pip-audit check."""
    if path not in _fonts:
        from fontTools.ttLib import TTFont

        font = TTFont(path, lazy=True)
        kern = {}
        if "kern" in font:
            for table in font["kern"].kernTables:
                kern.update(getattr(table, "kernTable", None) or {})
        _fonts[path] = (font.getBestCmap(), font["hmtx"], font["head"].unitsPerEm, kern)
    return _fonts[path]


def text_width(text, bold=False):
    """Width in points at BODY_PT (Liberation Sans is metric-compatible with Arial)."""
    path = _BOLD if bold else _REG
    if path is None:
        return len(text) * BODY_PT * 0.5  # crude fallback
    cmap, hmtx, upm, kern = _metrics(path)
    names = [cmap.get(ord(c), ".notdef") for c in text]
    units = sum(hmtx[n][0] for n in names) + sum(kern.get(pair, 0) for pair in zip(names, names[1:], strict=False))
    return units * BODY_PT / upm


def wrap_lines(runs, width):
    """Greedy wrap like Docs/Word. runs = [(text, bold)]. Breaks after spaces and hyphens.
    Returns list of line widths (pt)."""
    tokens = []  # (text, bold) tokens that end at a break opportunity
    for text, bold in runs:
        for m in re.finditer(r"[^\s-]*-|[^\s-]+\s*|\s+", text):
            tokens.append((m.group(0), bold))
    lines, cur, cur_trim = [], 0.0, 0.0
    for tok, bold in tokens:
        w = text_width(tok, bold)
        w_trim = text_width(tok.rstrip(), bold)
        if cur > 0 and cur + w_trim > width:
            lines.append(cur_trim)
            cur, cur_trim = 0.0, 0.0
        cur_trim = cur + w_trim
        cur += w
    if cur_trim > 0 or not lines:
        lines.append(cur_trim)
    return lines


# ---- docx helpers ----
def _set_run_font(run, size=BODY_PT, bold=None, color=None):
    run.font.name = FONT
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.insert(0, rfonts)
    for a in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        rfonts.set(qn(a), FONT)
    run.font.size = Pt(size)
    if bold is not None:
        run.font.bold = bold
    if color is not None:
        run.font.color.rgb = color


def _tight(p, before=0, after=0):
    pf = p.paragraph_format
    pf.space_before = Pt(before)
    pf.space_after = Pt(after)
    pf.line_spacing_rule = WD_LINE_SPACING.SINGLE


def _bottom_border(p):
    ppr = p._p.get_or_add_pPr()
    bdr = OxmlElement("w:pBdr")
    b = OxmlElement("w:bottom")
    b.set(qn("w:val"), "single")
    b.set(qn("w:sz"), "6")  # eighths of a point -> 0.75pt
    b.set(qn("w:space"), "1")
    b.set(qn("w:color"), "000000")
    bdr.append(b)
    ppr.append(bdr)


def _hyperlink(p, text, url, size=BODY_PT):
    r_id = p.part.relate_to(
        url, "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink", is_external=True
    )
    h = OxmlElement("w:hyperlink")
    h.set(qn("r:id"), r_id)
    r = OxmlElement("w:r")
    rpr = OxmlElement("w:rPr")
    rf = OxmlElement("w:rFonts")
    for a in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        rf.set(qn(a), FONT)
    rpr.append(rf)
    c = OxmlElement("w:color")
    c.set(qn("w:val"), "0000EE")
    rpr.append(c)
    u = OxmlElement("w:u")
    u.set(qn("w:val"), "single")
    rpr.append(u)
    sz = OxmlElement("w:sz")
    sz.set(qn("w:val"), str(size * 2))
    rpr.append(sz)
    r.append(rpr)
    t = OxmlElement("w:t")
    t.text = text
    t.set(qn("xml:space"), "preserve")
    r.append(t)
    h.append(r)
    p._p.append(h)


def _clean_heading_style(style, size, bold):
    style.font.name = FONT
    style.font.size = Pt(size)
    style.font.bold = bold
    style.font.italic = False
    style.font.color.rgb = RGBColor(0, 0, 0)
    rpr = style.element.get_or_add_rPr()
    rf = rpr.find(qn("w:rFonts"))
    if rf is not None:
        for a in list(rf.attrib):
            if "Theme" in a:
                del rf.attrib[a]
        for a in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
            rf.set(qn(a), FONT)
    pf = style.paragraph_format
    pf.space_before = Pt(0)
    pf.space_after = Pt(0)
    pf.line_spacing_rule = WD_LINE_SPACING.SINGLE


class Builder:
    def __init__(self):
        self.doc = Document()
        s = self.doc.sections[0]
        s.page_width, s.page_height = Inches(8.5), Inches(11)
        s.left_margin = s.right_margin = Inches(MARGIN_LR_IN)
        s.top_margin = s.bottom_margin = Inches(MARGIN_TB_IN)
        normal = self.doc.styles["Normal"]
        normal.font.name = FONT
        normal.font.size = Pt(BODY_PT)
        normal.paragraph_format.space_after = Pt(0)
        normal.paragraph_format.space_before = Pt(0)
        normal.paragraph_format.line_spacing_rule = WD_LINE_SPACING.SINGLE
        _clean_heading_style(self.doc.styles["Heading 1"], NAME_PT, False)
        _clean_heading_style(self.doc.styles["Heading 2"], H2_PT, True)
        self.paras = []  # (label, runs, width) for wrap checks

    def para(self, runs, label, width=TEXT_W_PT, before=0, style=None):
        p = self.doc.add_paragraph(style=style)
        _tight(p, before=before)
        for text, bold, *rest in runs:
            r = p.add_run(text)
            _set_run_font(r, bold=bold)
            if rest and rest[0]:
                r.font.italic = True
        self.paras.append((label, [(t, b) for t, b, *_ in runs], width))
        return p

    def name(self, text):
        p = self.doc.add_paragraph(style="Heading 1")
        _tight(p)
        _set_run_font(p.add_run(text), size=NAME_PT, bold=True, color=RGBColor(0, 0, 0))

    def contact(self, items):
        p = self.doc.add_paragraph()
        _tight(p)
        runs = []
        for i, it in enumerate(items):
            if i:
                _set_run_font(p.add_run(" | "))
                runs.append((" | ", False))
            if isinstance(it, dict):
                _hyperlink(p, it["text"], it["url"])
                runs.append((it["text"], False))
            else:
                _set_run_font(p.add_run(it))
                runs.append((it, False))
        self.paras.append(("Contact line", runs, TEXT_W_PT))

    def heading(self, text):
        p = self.doc.add_paragraph(style="Heading 2")
        _tight(p, before=6, after=2)
        p.paragraph_format.keep_with_next = True
        _bottom_border(p)
        _set_run_font(p.add_run(text), size=H2_PT, bold=True, color=RGBColor(0, 0, 0))

    def bullet(self, text, label):
        p = self.doc.add_paragraph(style="List Bullet")
        _tight(p)
        p.paragraph_format.left_indent = Pt(BULLET_LEFT_TW / 20)
        p.paragraph_format.first_line_indent = Pt(-BULLET_HANG_TW / 20)
        _set_run_font(p.add_run(text))
        self.paras.append((label, [(text, False)], BULLET_W_PT))

    def save(self, path):
        self.doc.save(path)


def sentences(text):
    return [s for s in re.split(r"(?<=[.!?])\s+(?=[A-Z])", text.strip()) if s]


def build(spec, out_dir, make_pdf=True, rules: Rules | None = None):
    errors, warnings = [], []
    title = spec.get("title") or "Resume"
    safe_title = re.sub(r"[^\w.\-]+", "_", title).strip("_")
    b = Builder()

    # ---- whole-spec text rules ----
    blob = json.dumps(spec, ensure_ascii=False)
    rules = rules or Rules()
    errors.extend(rules.errors_for(blob))
    warnings.extend(rules.warnings_for(blob))

    b.name(spec.get("name", "Alex Le"))
    contact = spec.get("contact", [])
    for it in contact:
        txt = it["text"] + " " + it.get("url", "") if isinstance(it, dict) else it
        if PORTFOLIO_HINT.search(txt):
            errors.append(f'Header should hold the GitHub link only, no portfolio link: "{txt.strip()}".')
    b.contact(contact)

    order = spec.get("section_order", ["summary", "skills", "experience", "projects", "education"])
    for sec in order:
        if sec == "summary" and spec.get("summary"):
            b.heading("Summary")
            n = len(sentences(spec["summary"]))
            if n > MAX_SUMMARY_SENTENCES:
                errors.append(f"Summary has {n} sentences; max {MAX_SUMMARY_SENTENCES}.")
            b.para([(spec["summary"], False)], "Summary")
        elif sec == "skills" and spec.get("skills"):
            b.heading("Skills")
            for s in spec["skills"]:
                label = s["label"].strip()
                if " " in label or "&" in label or "/" in label:
                    errors.append(f'Skill label "{label}" must be one word (e.g. Tools, Testing, Backend).')
                b.para([(label, True), (": " + s["items"], False)], f"Skills: {label}")
        elif sec == "experience" and spec.get("experience"):
            b.heading("Experience")
            for i, job in enumerate(spec["experience"]):
                head = job["title"]
                rest = (f", {job['team']}" if job.get("team") else "") + f" | {job['org']}"
                runs = [(head, True), (rest, False)]
                if job.get("dates"):
                    runs += [(" | ", False), (job["dates"], False, True)]
                b.para(runs, f"Job line: {head}", before=4 if i else 0)
                n = len(job.get("bullets", []))
                if n > MAX_JOB_BULLETS:
                    errors.append(f"{head}: {n} bullets; hard max {MAX_JOB_BULLETS}.")
                elif n > TARGET_JOB_BULLETS:
                    warnings.append(
                        f"{head}: {n} bullets (target {TARGET_JOB_BULLETS}); keep only if each maps to a posting requirement."
                    )
                for j, t in enumerate(job.get("bullets", []), 1):
                    b.bullet(t, f"{head} bullet {j}")
        elif sec == "projects" and spec.get("projects"):
            b.heading("Projects")
            for i, pr in enumerate(spec["projects"]):
                p = b.para([(pr["name"], True)], f"Project line: {pr['name']}", before=4 if i else 0)
                runs = [(pr["name"], True)]
                if pr.get("stack"):
                    _set_run_font(p.add_run(f" | {pr['stack']}"))
                    runs.append((f" | {pr['stack']}", False))
                links = pr.get("links", [])
                if links:
                    _set_run_font(p.add_run(" | "))
                    runs.append((" | ", False))
                    for k, ln in enumerate(links):
                        if k:
                            _set_run_font(p.add_run(" · "))
                            runs.append((" · ", False))
                        _hyperlink(p, ln["text"], ln["url"])
                        runs.append((ln["text"], False))
                if pr.get("year"):
                    _set_run_font(p.add_run(" | "))
                    yr = p.add_run(str(pr["year"]))
                    _set_run_font(yr)
                    yr.font.italic = True
                    runs.append((f" | {pr['year']}", False))
                b.paras[-1] = (f"Project line: {pr['name']}", runs, TEXT_W_PT)
                n = len(pr.get("bullets", []))
                if n > MAX_PROJECT_BULLETS:
                    errors.append(f"{pr['name']}: {n} bullets; max {MAX_PROJECT_BULLETS} per project.")
                for j, t in enumerate(pr.get("bullets", []), 1):
                    b.bullet(t, f"{pr['name']} bullet {j}")
        elif sec == "education" and (spec.get("education") or spec.get("certificates")):
            b.heading("Education")
            for ed in spec.get("education", []):
                runs = [(ed["degree"], True)] + ([(f" | {ed['school']}", False)] if ed.get("school") else [])
                b.para(runs, f"Education: {ed['degree'][:30]}")
            if spec.get("certificates"):
                b.para([("Certificates", True), (": " + spec["certificates"], False)], "Certificates")
        elif sec not in ("summary", "skills", "experience", "projects", "education"):
            warnings.append(f'Unknown section "{sec}" ignored.')

    # ---- wrap check: wrapped last line must be >= 50% full ----
    for label, runs, width in b.paras:
        lines = wrap_lines(runs, width)
        if len(lines) > 1:
            fill = lines[-1] / width
            if fill < MIN_LAST_LINE_FILL:
                avg = text_width("abcdefghijklmnopqrstuvwxyz ") / 27
                cut = int((lines[-1]) / avg) + 1
                add = int((MIN_LAST_LINE_FILL * width - lines[-1]) / avg) + 1
                errors.append(
                    f"{label}: wraps to {len(lines)} lines, last line {fill:.0%} full. "
                    f"Cut ~{cut} chars to end a line earlier, or add ~{add} supported chars."
                )

    os.makedirs(out_dir, exist_ok=True)
    docx_path = os.path.abspath(os.path.join(out_dir, safe_title + ".docx"))
    b.save(docx_path)

    pages, pdf_path = None, None
    if make_pdf and shutil.which("soffice"):
        with tempfile.TemporaryDirectory() as td:
            subprocess.run(
                ["soffice", "--headless", "--convert-to", "pdf", "--outdir", td, docx_path],
                capture_output=True,
                text=True,
                timeout=180,
            )
            tmp_pdf = os.path.join(td, safe_title + ".pdf")
            if os.path.exists(tmp_pdf):
                pdf_path = os.path.abspath(os.path.join(out_dir, safe_title + ".pdf"))
                shutil.copy(tmp_pdf, pdf_path)
                info = subprocess.run(["pdfinfo", pdf_path], capture_output=True, text=True).stdout
                m = re.search(r"Pages:\s+(\d+)", info)
                pages = int(m.group(1)) if m else None
            else:
                warnings.append("PDF conversion failed; page count not checked.")
        if pages and pages > MAX_PAGES:
            errors.append(f"Resume is {pages} pages; max {MAX_PAGES}. Trim the least relevant bullets.")
    elif make_pdf:
        warnings.append("LibreOffice not found; page count not checked.")

    with open(docx_path, "rb") as fh:
        sha = hashlib.sha256(fh.read()).hexdigest()
    return {
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "pages": pages,
        "docx": docx_path,
        "pdf": pdf_path,
        "upload": {
            "title": title,
            "contentMimeType": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "upload_ref": f"sha256:{sha}:{docx_path}",
        },
    }
