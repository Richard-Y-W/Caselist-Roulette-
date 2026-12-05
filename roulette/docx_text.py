"""Read Word paragraph text and heading metadata without per-run style objects."""
import io
import re
import zipfile

from docx.enum.text import WD_COLOR_INDEX
from lxml import etree

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def parse_xml(data):
    parser = etree.XMLParser(resolve_entities=False, no_network=True, remove_comments=True)
    root = etree.fromstring(data, parser)
    if root.getroottree().docinfo.doctype:
        raise ValueError("Word XML with a document type declaration is not supported.")
    return root


def property_values(parent):
    if parent is None:
        return {}
    values = {}
    for name, key in (("b", "bold"), ("i", "italic"), ("u", "underline")):
        item = parent.find(W + name)
        if item is not None:
            values[key] = item.get(W + "val", "1").lower() not in ("0", "false", "off", "none")
    item = parent.find(W + "highlight")
    if item is not None:
        try:
            values["highlight"] = int(WD_COLOR_INDEX.from_xml(item.get(W + "val")))
        except (ValueError, TypeError):
            pass
    return values


def read_docx_paragraphs(data):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        styles = {}
        if "word/styles.xml" in archive.namelist():
            for style in parse_xml(archive.read("word/styles.xml")).findall(W + "style"):
                key = style.get(W + "styleId", "")
                name, base = style.find(W + "name"), style.find(W + "basedOn")
                styles[key] = {"name": name.get(W + "val", key) if name is not None else key,
                               "base": base.get(W + "val", "") if base is not None else "",
                               "props": property_values(style.find(W + "rPr"))}
        resolved = {}

        def props(style_id, visited=()):
            if style_id in resolved:
                return resolved[style_id]
            if not style_id or style_id not in styles or style_id in visited:
                return {}
            style = styles[style_id]
            value = {**props(style["base"], (*visited, style_id)), **style["props"]}
            resolved[style_id] = value
            return value

        body = parse_xml(archive.read("word/document.xml")).find(W + "body")
        if body is None:
            return []
        paragraphs = []
        for source_index, p in enumerate(body.iter(W + "p"), 1):
            ppr = p.find(W + "pPr")
            pstyle = ppr.find(W + "pStyle") if ppr is not None else None
            style_id = pstyle.get(W + "val", "Normal") if pstyle is not None else "Normal"
            style_name = styles.get(style_id, {}).get("name", style_id)
            base_props = props(style_id)
            runs = []
            for run in p.iter(W + "r"):
                # Nested text-box paragraphs are emitted separately, not twice.
                if next(run.iterancestors(W + "p"), None) is not p:
                    continue
                if any(a.tag == W + "del" for a in run.iterancestors()):
                    continue
                pieces = []
                for node in run.iter():
                    if node.tag == W + "t":
                        pieces.append(node.text or "")
                    elif node.tag in (W + "tab", W + "ptab"):
                        pieces.append("\t")
                    elif node.tag == W + "cr" or (node.tag == W + "br" and node.get(W + "type", "textWrapping") == "textWrapping"):
                        pieces.append("\n")
                    elif node.tag == W + "noBreakHyphen":
                        pieces.append("-")
                text = "".join(pieces)
                if not text:
                    continue
                rpr = run.find(W + "rPr")
                rstyle = rpr.find(W + "rStyle") if rpr is not None else None
                formatting = {**base_props, **props(rstyle.get(W + "val", "") if rstyle is not None else ""), **property_values(rpr)}
                runs.append({"text": text, "bold": formatting.get("bold", False),
                             "italic": formatting.get("italic", False), "underline": formatting.get("underline", False),
                             "highlight": formatting.get("highlight")})
            text = "".join(r["text"] for r in runs)
            if text.strip():
                paragraphs.append({"text": text, "heading": bool(re.search(r"heading|\btag\b", style_name, re.I)),
                                   "style": style_name, "runs": runs, "source_paragraph": source_index})
        return paragraphs
