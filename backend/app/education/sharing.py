"""The copy of a lecture file that students get. The professor's original is only read, never changed.

PPTX: without speaker notes, hidden slides and comments. DOCX: without comments. PDF: unchanged.
The finished copy is checked again. If anything private is still in it, or the file cannot be read, nothing is sent.

Not removed: tracked changes and hidden text in DOCX, data behind charts and embedded files, parts of cropped
pictures, objects placed outside a slide, and comments in PDF files.
"""
import io
import re
import zipfile
from pathlib import Path

import docx
import pptx

R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
# Parts that hold notes, comments, or traces of them: old versions of slides, slide titles, a picture of slide 1.
PRIVATE = re.compile(r"(notesSlide|comment|people|persons?|changesInfo|revisionInfo|extended-properties|core-properties|custom-properties|thumbnail)", re.I)
PRIVATE_FILE = re.compile(r"(notesSlides/|comment|people\.xml|persons?/|changesInfo|revisionInfo|docProps/(app|core|custom)\.xml|thumbnail)", re.I)
COMMENT_MARKS = ("commentRangeStart", "commentRangeEnd", "commentReference")


class NotShareable(Exception):
    pass


def student_copy(path: Path) -> bytes:
    clean = {".pptx": _clean_pptx, ".docx": _clean_docx}.get(path.suffix.lower())
    if clean is None:
        return path.read_bytes()
    try:
        return clean(path)
    except NotShareable:
        raise
    except Exception as error:  # unreadable or unusual file: never fall back to the original
        raise NotShareable(type(error).__name__) from error


def _local(element) -> str:
    return element.tag.rsplit("}", 1)[-1] if isinstance(element.tag, str) else ""


def _drop(part, rel_id: str) -> None:
    """Removes a link to another part, and whatever in this part used it. Parts nobody links to are not saved."""
    part.rels.pop(rel_id)
    root = getattr(part, "_element", None)
    if root is not None:
        for element in [e for e in root.iter() if any(k.startswith(R) and v == rel_id for k, v in e.attrib.items())]:
            element.getparent().remove(element)


def _drop_private(package) -> None:
    links = package._rels if hasattr(package, "_rels") else package.rels  # python-pptx / python-docx
    for rel_id, rel in list(links.items()):
        if PRIVATE.search(rel.reltype):
            links.pop(rel_id)
    for part in list(package.iter_parts()):
        for rel_id, rel in list(part.rels.items()):
            if PRIVATE.search(rel.reltype):
                _drop(part, rel_id)


def _save(document) -> tuple[bytes, zipfile.ZipFile]:
    out = io.BytesIO()
    document.save(out)
    saved = zipfile.ZipFile(io.BytesIO(out.getvalue()))
    if any(PRIVATE_FILE.search(name) for name in saved.namelist()):
        raise NotShareable("private parts are left")
    return out.getvalue(), saved


def _clean_pptx(path: Path) -> bytes:
    deck = pptx.Presentation(str(path))
    hidden = [s.part for s in deck.slides if s._element.get("show") in ("0", "false")]
    visible = len(deck.slides) - len(hidden)
    if not visible:
        raise NotShareable("every slide is hidden")
    root = deck.part._element
    ids = [e.get("id") for e in root.sldIdLst if deck.part.rels[e.get(R + "id")].target_part in hidden]
    for part in list(deck.part.package.iter_parts()):  # the slide list, and buttons on other slides that jump there
        for rel_id, rel in list(part.rels.items()):
            if not rel.is_external and rel.target_part in hidden:
                _drop(part, rel_id)
    for element in [e for e in root.iter() if _local(e) == "sldId" and e.get("id") in ids]:  # named sections
        element.getparent().remove(element)
    _drop_private(deck.part.package)
    data, saved = _save(deck)
    slides = [n for n in saved.namelist() if re.fullmatch(r"ppt/slides/[^/]+\.xml", n)]
    again = pptx.Presentation(io.BytesIO(data)).slides
    if len(slides) != visible or len(again) != visible or any(s._element.get("show") in ("0", "false") for s in again):
        raise NotShareable("hidden slides are left")
    return data


def _clean_docx(path: Path) -> bytes:
    document = docx.Document(str(path))
    for part in document.part.package.iter_parts():
        root = getattr(part, "_element", None)
        if root is not None:
            for element in [e for e in root.iter() if _local(e) in COMMENT_MARKS]:
                element.getparent().remove(element)
    _drop_private(document.part.package)
    data, saved = _save(document)
    if any(b"commentR" in saved.read(name) for name in saved.namelist() if name.endswith(".xml")):  # e.g. in a footnote
        raise NotShareable("comment marks are left")
    docx.Document(io.BytesIO(data))  # it still opens
    return data
