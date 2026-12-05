"""Extract source paragraphs without generating or shortening evidence text."""
import io
import re
import zipfile
from collections import Counter
from pathlib import Path

from docx import Document
from docx.shared import Inches, Pt, RGBColor
from pypdf import PdfReader
from .docx_text import read_docx_paragraphs

MAX_FILE = 25 * 1024 * 1024
SUPPORTED = {".docx", ".pdf", ".txt", ".md"}


def plain_paragraph(text, heading=False):
    return {"text": text, "heading": heading, "runs": [{"text": text}]}


def validate_file(name, data):
    suffix = Path(name).suffix.lower()
    if suffix not in SUPPORTED:
        raise ValueError("Choose a .docx, .pdf, .txt, or .md file. Legacy .doc files must be saved as .docx first.")
    if not data or len(data) > MAX_FILE:
        raise ValueError("Files must be nonempty and no larger than 25 MB.")
    if suffix == ".docx":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                if len(z.infolist()) > 10000 or sum(i.file_size for i in z.infolist()) > 120 * 1024 * 1024:
                    raise ValueError("This Word document expands beyond the import limit.")
                if "word/document.xml" not in z.namelist():
                    raise ValueError("This is not a valid .docx document.")
        except zipfile.BadZipFile as exc:
            raise ValueError("This is not a valid .docx document.") from exc
    return suffix


def run_property(run, attr):
    value = getattr(run, attr, None)
    if value is None and run.style:
        value = getattr(run.style.font, attr, None)
    return value


def docx_paragraph(p):
    style = p.style.name if p.style else ""
    heading = bool(re.search(r"heading|\btag\b", style, re.I))
    runs = []
    # Include runs within hyperlinks as well as ordinary runs.
    for part in p.iter_inner_content():
        for r in ([part] if hasattr(part, "font") else part.runs):
            highlight = r.font.highlight_color
            if highlight is None and r.style:
                highlight = r.style.font.highlight_color
            runs.append({"text": r.text, "bold": bool(run_property(r, "bold")),
                         "italic": bool(run_property(r, "italic")),
                         "underline": bool(run_property(r, "underline")),
                         "highlight": int(highlight) if highlight is not None else None})
    return {"text": "".join(r["text"] for r in runs), "heading": heading,
            "style": style, "runs": runs}


def paragraphs_from_file(name, data):
    suffix = validate_file(name, data)
    warning = "Card boundaries and citations are inferred. Review against the original before use."
    if suffix == ".docx":
        paragraphs = read_docx_paragraphs(data)
    elif suffix == ".pdf":
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise ValueError("Unlock this PDF before importing it.")
        if len(reader.pages) > 400:
            raise ValueError("PDF imports are limited to 400 pages. Split this document first.")
        paragraphs = []
        for page_number, page in enumerate(reader.pages, 1):
            text = page.extract_text() or ""
            paragraphs.extend({**plain_paragraph(p.strip()), "page": page_number} for p in re.split(r"\n\s*\n", text) if p.strip())
        warning += " PDF text has no original highlighting; scanned PDFs need OCR before import."
    else:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ValueError("Save this text file with UTF-8 encoding before importing.") from exc
        paragraphs = [{**plain_paragraph(line, bool(re.match(r"^#{1,6}\s", line))), "line": index}
                      for index, line in enumerate(text.splitlines(), 1) if line.strip()]
        warning += " Plain text has no original highlighting."
    paragraphs = [p for p in paragraphs if p["text"].strip()]
    if not paragraphs:
        raise ValueError("No readable text found. Scanned PDFs need OCR; Google Docs must be downloaded as .docx.")
    if sum(len(p["text"]) for p in paragraphs) > 4_000_000:
        raise ValueError("Document text exceeds the 4 million character import limit.")
    return paragraphs, warning


def looks_citation(text):
    return bool(re.search(r"https?://|\b(?:19|20)\d{2}\b|\b[A-Z][a-z]+(?:\s+et al\.?)?\s*['’]?\d{2}\b", text))


def extract(name, data):
    paragraphs, warning = paragraphs_from_file(name, data)
    groups, current, title = [], [], Path(name).stem
    for i, p in enumerate(paragraphs):
        short = len(p["text"]) <= 500
        bold = short and p["runs"] and all(r.get("bold") for r in p["runs"] if r["text"].strip())
        next_is_cite = i + 1 < len(paragraphs) and looks_citation(paragraphs[i + 1]["text"])
        boundary = short and (p["heading"] or (bold and next_is_cite))
        if boundary:
            if current:
                groups.append((title, current))
                current = []
            title = re.sub(r"^#{1,6}\s+", "", p["text"]).strip()
        else:
            current.append(p)
    if current:
        groups.append((title, current))
    # A document made solely of headings still has recoverable source text.
    if not groups:
        groups = [(Path(name).stem, paragraphs)]
    cards = []
    for title, ps in groups:
        citation = next((p["text"] for p in ps[:3] if looks_citation(p["text"])), "")
        cards.append({"title": title[:500], "citation": citation[:4000],
                      "text": "\n\n".join(p["text"] for p in ps), "paragraphs": ps})
    return cards, warning


STOP = set("the a an of to and or in is are was were be been being for from as at by with that this these those it its they their we our you your can could would should will may might not on into than then but if also has have had do does did which who what how why aff neg affirmative negative contention advantage disadvantage card evidence says say us about more most all any some one two three no yes".split())


def suggest_queries(paragraphs):
    headings = [re.sub(r"^#{1,6}\s+", "", p["text"]).strip() for p in paragraphs if p.get("heading")]
    text = " ".join(p["text"] for p in paragraphs)
    words = [w.lower() for w in re.findall(r"[A-Za-z][A-Za-z-]{2,}", text) if w.lower() not in STOP]
    pairs = Counter(" ".join(pair) for pair in zip(words, words[1:]) if pair[0] != pair[1])
    singles = Counter(words)
    # Preserve distinctive legal mechanisms and expanded acronyms. Whole debate
    # tags are often sentences: searching their first 160 characters obscures
    # the operative phrase and produces weak source matches.
    named = []
    heading_text = "\n".join(headings)
    for pattern in (r"\((?:or\s+)?([A-Z][A-Za-z-]+(?:\s+[A-Z][A-Za-z-]+){1,7})\)",
                    r"\b((?:[A-Z][a-z]+\s+){1,5}(?:Act|Clause|Court|Doctrine|Amendment|Program|General))\b"):
        named.extend('"' + match + '"' for match in re.findall(pattern, heading_text))
    acronyms = [word for word, _ in Counter(re.findall(r"\b[A-Z]{3,8}\b", heading_text)).most_common(4)
                if word not in {"AND", "BUT", "THE", "OFF", "CASE", "SOLVENCY", "TOC", "DOCX", "PDF"}]
    short_headings = [h for h in headings if len(h) <= 64 and 2 <= len(h.split()) <= 8
                      and not re.search(r"open source|\b(?:octas|semis|finals|round\s+\d)\b|\bshould\s*$", h, re.I)
                      and not re.fullmatch(r"[\d\W]*(?:[1-9][AN][CR]|OFF|CASE)[\d\W]*", h, re.I)]
    queries = []
    for q in named[:4] + acronyms + short_headings[:4] + [p for p, _ in pairs.most_common(12)] + [w for w, _ in singles.most_common(5)]:
        q = re.sub(r"[|~^;?!&%$*+=]", " ", q).strip()[:160]
        if q and q.lower() not in [x.lower() for x in queries]:
            queries.append(q)
    return queries[:12]


def relevant_paragraphs(paragraphs, query):
    """Select lexical matches plus adjacent context. Never generate source text."""
    terms = {w.lower() for w in re.findall(r"\w[\w-]*", query) if w.lower() not in STOP}
    if not terms:
        return list(range(len(paragraphs)))
    ranked = sorted(enumerate(paragraphs), key=lambda pair: sum(
        len(re.findall(r"\b" + re.escape(t) + r"\b", pair[1]["text"], re.I)) for t in terms), reverse=True)
    selected = set()
    for index, p in ranked[:3]:
        if any(re.search(r"\b" + re.escape(t) + r"\b", p["text"], re.I) for t in terms):
            selected.update(range(max(0, index - 1), min(len(paragraphs), index + 2)))
    return sorted(selected)


def export_docx(block, cards):
    doc = Document()
    sec = doc.sections[0]
    sec.top_margin = sec.bottom_margin = Inches(0.65)
    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(11)
    normal.paragraph_format.space_after = Pt(5)
    doc.add_heading(block["title"], 0)
    if block["target"]:
        doc.add_paragraph("Answering: " + block["target"])
    doc.add_paragraph("Research packet • Keyword-selected source excerpts, not a verified round-ready block. Check full documents for context.", style="Caption")
    evidence_number = 0
    for item in block["items"]:
        if item["kind"] == "heading":
            doc.add_heading(item["text"], 1)
        elif item["kind"] == "analysis":
            doc.add_paragraph("Team research notes", style="Caption")
            doc.add_paragraph(item["text"])
        elif item["kind"] == "card":
            evidence_number += 1
            card = cards[item["card_id"]]
            doc.add_heading(f"[E{evidence_number}] " + card["title"], 2)
            indices = item.get("paragraph_indices") or list(range(len(card["paragraphs"])))
            selected = [(i, card["paragraphs"][i]) for i in indices]
            if card["citation"] and card["citation"] not in [p["text"] for _, p in selected]:
                doc.add_paragraph(card["citation"])
            previous = None
            for index, source_p in selected:
                if previous is not None and index != previous + 1:
                    doc.add_paragraph("[Noncontiguous source excerpt follows]", style="Caption")
                doc.add_paragraph(source_p["text"])
                previous = index
            provenance = doc.add_paragraph(style="Caption")
            provenance.add_run("Source file: " + card["document_name"])
            if card.get("source_url"):
                provenance.add_run("\n" + card["source_url"])
            if not card.get("reviewed"):
                provenance.add_run("\nExtraction not yet marked reviewed.")
            if not card["citation"]:
                provenance.add_run("\nCitation not identified. Check the original source document.")
    footer = sec.footer.paragraphs[0]
    footer.add_run("Caselist Roulette • Research packet").font.color.rgb = RGBColor.from_string("777777")
    output = io.BytesIO()
    doc.save(output)
    return output.getvalue()
