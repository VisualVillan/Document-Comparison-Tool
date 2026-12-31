# -*- coding: utf-8 -*-
"""Structured text extraction from .docx, .pptx and plain-text files.

No external dependencies: Office formats are just ZIP archives full of XML.
Each document becomes a list of 'items', where an item is one logical line
(paragraph, table row, slide title, speaker note...).
"""

import io
import os
import re
import zipfile
import xml.etree.ElementTree as ET

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
PKG_R = "{http://schemas.openxmlformats.org/package/2006/relationships}"

# Heading style names, including the Spanish ones Word uses on localized builds
HEADING_RE = re.compile(r"^(heading|title|subtitle|t\w{0,2}tulo|subt\w{0,2}tulo)", re.I)

NBSP = " "
ZWSP = "​"


def item(text, kind="para", section="", level=0, meta=None):
    """One logical line of a document."""
    return {
        "text": text,
        "kind": kind,
        "section": section,
        "level": level,
        "meta": meta or {},
    }


def _clean(text):
    """Normalize odd whitespace while keeping the shape of the paragraph."""
    text = text.replace(NBSP, " ").replace(ZWSP, "")
    text = re.sub(r"[ \t]+", " ", text)
    return text.strip()


def _collect_text(el, text_tag, br_tags=(), tab_tags=(), skip_tags=(), img_tags=()):
    """Walk the XML in document order and build a paragraph's text."""
    out = []
    for child in el:
        tag = child.tag
        if tag in skip_tags:
            continue
        if tag == text_tag:
            out.append(child.text or "")
        elif tag in br_tags:
            out.append(" ")
        elif tag in tab_tags:
            out.append("\t")
        elif tag in img_tags:
            out.append(" [image] ")
        else:
            out.append(
                _collect_text(child, text_tag, br_tags, tab_tags, skip_tags, img_tags)
            )
    return "".join(out)


# --------------------------------------------------------------------------- #
#  Word (.docx)
# --------------------------------------------------------------------------- #
def _docx_style_map(zf):
    """styleId -> human-readable style name."""
    styles = {}
    try:
        root = ET.fromstring(zf.read("word/styles.xml"))
    except (KeyError, ET.ParseError):
        return styles
    for st in root.iter(W + "style"):
        sid = st.get(W + "styleId") or ""
        name_el = st.find(W + "name")
        name = name_el.get(W + "val") if name_el is not None else sid
        styles[sid] = name or sid
    return styles


def _docx_paragraph(p, styles):
    text = _clean(
        _collect_text(
            p,
            W + "t",
            (W + "br", W + "cr"),
            (W + "tab",),
            # w:del is text removed with track changes: treat it as already gone
            skip_tags=(W + "del", W + "proofErr"),
            img_tags=(W + "drawing", W + "pict", W + "object"),
        )
    )
    style_id = ""
    level = 0
    ppr = p.find(W + "pPr")
    if ppr is not None:
        pstyle = ppr.find(W + "pStyle")
        if pstyle is not None:
            style_id = pstyle.get(W + "val") or ""
        outline = ppr.find(W + "outlineLvl")
        if outline is not None:
            try:
                level = int(outline.get(W + "val") or 0) + 1
            except ValueError:
                level = 0
    style_name = styles.get(style_id, style_id)
    kind = "para"
    if HEADING_RE.match(style_name or "") or HEADING_RE.match(style_id or ""):
        kind = "heading"
        m = re.search(r"(\d+)", style_name or style_id or "")
        level = int(m.group(1)) if m else (level or 1)
    return text, kind, level, style_name


def _docx_comments(zf):
    comments = []
    try:
        root = ET.fromstring(zf.read("word/comments.xml"))
    except (KeyError, ET.ParseError):
        return comments
    for c in root.iter(W + "comment"):
        body = " ".join(
            _clean(
                _collect_text(
                    p, W + "t", (W + "br", W + "cr"), (W + "tab",), skip_tags=(W + "del",)
                )
            )
            for p in c.iter(W + "p")
        )
        text = _clean(body)
        if text:
            comments.append(
                {
                    "author": c.get(W + "author") or "Anonymous",
                    "date": (c.get(W + "date") or "")[:10],
                    "text": text,
                }
            )
    return comments


def extract_docx(data, include_notes=False):
    zf = zipfile.ZipFile(io.BytesIO(data))
    styles = _docx_style_map(zf)
    root = ET.fromstring(zf.read("word/document.xml"))
    body = root.find(W + "body")
    items = []
    state = {"section": ""}

    def walk(container):
        for el in container:
            if el.tag == W + "p":
                text, kind, level, style_name = _docx_paragraph(el, styles)
                if not text:
                    continue
                if kind == "heading":
                    state["section"] = text
                items.append(
                    item(text, kind, state["section"], level, {"style": style_name})
                )
            elif el.tag == W + "tbl":
                for ri, row in enumerate(el.findall(W + "tr")):
                    cells = []
                    for cell in row.findall(W + "tc"):
                        parts = [
                            _docx_paragraph(p, styles)[0] for p in cell.findall(W + "p")
                        ]
                        cells.append(" ".join(t for t in parts if t))
                    line = " | ".join(cells).strip()
                    if line.strip(" |"):
                        items.append(
                            item(line, "table", state["section"], 0, {"row": ri + 1})
                        )
            elif el.tag == W + "sdt":
                content = el.find(W + "sdtContent")
                if content is not None:
                    walk(content)

    if body is not None:
        walk(body)

    tracked = len(list(root.iter(W + "ins"))) + len(list(root.iter(W + "del")))
    info = {
        "comments": _docx_comments(zf),
        "tracked": tracked,
        "kind": "Word",
    }
    return items, info


# --------------------------------------------------------------------------- #
#  PowerPoint (.pptx)
# --------------------------------------------------------------------------- #
def _slide_order(zf):
    """Slide paths in the real presentation order."""
    names = [n for n in zf.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n)]
    try:
        pres = ET.fromstring(zf.read("ppt/presentation.xml"))
        rels = ET.fromstring(zf.read("ppt/_rels/presentation.xml.rels"))
        rel_map = {
            rel.get("Id"): rel.get("Target") for rel in rels.iter(PKG_R + "Relationship")
        }
        ordered = []
        for sld in pres.iter(P + "sldId"):
            target = (rel_map.get(sld.get(R + "id")) or "").replace("../", "").lstrip("/")
            path = target if target.startswith("ppt/") else "ppt/" + target
            if path in names and path not in ordered:
                ordered.append(path)
        for n in names:
            if n not in ordered:
                ordered.append(n)
        if ordered:
            return ordered
    except (KeyError, ET.ParseError):
        pass
    return sorted(names, key=lambda n: int(re.search(r"(\d+)", n).group(1)))


def _shape_paragraphs(sp):
    out = []
    for para in sp.iter(A + "p"):
        text = _clean(_collect_text(para, A + "t", (A + "br",)))
        if text:
            out.append(text)
    return out


def _shape_top(sp):
    """Vertical position of a shape, so slides read top to bottom."""
    off = sp.find(".//" + A + "off")
    if off is not None:
        try:
            return int(off.get("y") or 0)
        except (TypeError, ValueError):
            return 0
    return 10 ** 9


def extract_pptx(data, include_notes=False):
    zf = zipfile.ZipFile(io.BytesIO(data))
    items = []
    for idx, path in enumerate(_slide_order(zf), start=1):
        root = ET.fromstring(zf.read(path))
        section = "Slide %d" % idx
        items.append(item(section, "slide", section, 0, {"slide": idx}))
        shapes = sorted(root.iter(P + "sp"), key=_shape_top)
        for sp in shapes:
            ph = sp.find(".//" + P + "ph")
            is_title = ph is not None and (ph.get("type") or "") in ("title", "ctrTitle")
            for text in _shape_paragraphs(sp):
                items.append(
                    item(
                        text,
                        "heading" if is_title else "para",
                        section,
                        1 if is_title else 0,
                        {"slide": idx},
                    )
                )
        for tbl in root.iter(A + "tbl"):
            for row in tbl.iter(A + "tr"):
                cells = [" ".join(_shape_paragraphs(tc)) for tc in row.iter(A + "tc")]
                line = " | ".join(cells).strip()
                if line.strip(" |"):
                    items.append(item(line, "table", section, 0, {"slide": idx}))
        if include_notes:
            notes_path = path.replace("slides/slide", "notesSlides/notesSlide")
            if notes_path in zf.namelist():
                nroot = ET.fromstring(zf.read(notes_path))
                for sp in nroot.iter(P + "sp"):
                    for text in _shape_paragraphs(sp):
                        if text.isdigit():          # slide number placeholder
                            continue
                        items.append(
                            item("[Notes] " + text, "notes", section, 0, {"slide": idx})
                        )
    return items, {"comments": [], "tracked": 0, "kind": "PowerPoint"}


# --------------------------------------------------------------------------- #
#  Plain text
# --------------------------------------------------------------------------- #
def extract_text(data, include_notes=False):
    raw = None
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            raw = data.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if raw is None:
        raw = data.decode("utf-8", "replace")
    items = []
    section = ""
    for line in raw.splitlines():
        text = _clean(line)
        if not text:
            continue
        kind = "para"
        if text.startswith("#"):
            kind = "heading"
            section = text.lstrip("# ").strip()
        items.append(item(text, kind, section))
    return items, {"comments": [], "tracked": 0, "kind": "Text"}


# --------------------------------------------------------------------------- #
SUPPORTED = (".docx", ".pptx", ".txt", ".md", ".csv", ".tex")


def extract(filename, data, include_notes=False):
    ext = os.path.splitext(filename)[1].lower()
    if ext == ".docx":
        return extract_docx(data, include_notes)
    if ext == ".pptx":
        return extract_pptx(data, include_notes)
    if ext in (".txt", ".md", ".csv", ".tex", ".py", ".json"):
        return extract_text(data, include_notes)
    if ext in (".doc", ".ppt"):
        raise ValueError(
            "%s files (Office 97-2003) cannot be read directly. "
            "Open the file in Word/PowerPoint and save it as .docx or .pptx." % ext
        )
    raise ValueError("Unsupported format: %s" % (ext or "file without extension"))
