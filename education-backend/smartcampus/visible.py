"""Produce the same visible document for processing and student delivery.

Reject unsupported content instead of passing the original through on failure.
"""
import io
import re
import zipfile
from pathlib import Path

import docx
import pptx

R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
# Parts that hold notes, comments, or traces of them: old versions of slides, slide titles, a picture of slide 1.
PRIVATE = re.compile(r"(notesSlide|comment|people|persons?|changesInfo|revisionInfo|customXml|extended-properties|core-properties|custom-properties|thumbnail)", re.I)
PRIVATE_FILE = re.compile(r"(notesSlides/|customXml/|comment|people\.xml|persons?/|changesInfo|revisionInfo|docProps/(app|core|custom)\.xml|thumbnail)", re.I)
COMMENT_MARKS = ("commentRangeStart", "commentRangeEnd", "commentReference")


class NotShareable(Exception):
    pass


def student_copy(path: Path) -> bytes:
    clean = {".pptx": _clean_pptx, ".docx": _clean_docx}.get(path.suffix.lower())
    try:
        if path.suffix.lower() == ".pdf":
            return _clean_pdf(path)
        if clean is None:
            raise NotShareable("Unsupported file type")
        _office_preflight(path)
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

def _office_preflight(path):
    from lxml import etree
    with zipfile.ZipFile(path) as archive:
        entries = archive.infolist()
        if len(entries) > 5000 or sum(z.file_size for z in entries) > 250 * 1024**2:
            raise NotShareable("Office expansion limit")
        names = [z.filename.lower().replace(chr(92), "/") for z in entries]
        if len(names) != len(set(names)):
            raise NotShareable("Ambiguous Office parts")
        for z, name in zip(entries, names):
            if any(k in name for k in ("/embeddings/", "/activex/", "vbaproject", "/charts/", "/oleobjects/")):
                raise NotShareable("Embedded data")
            if not name.endswith((".xml", ".rels")):
                continue
            xml = etree.fromstring(archive.read(z), etree.XMLParser(resolve_entities=False, no_network=True))
            if xml.getroottree().docinfo.doctype:
                raise NotShareable("Unexpected document type")
            if xml.xpath("//comment()"):
                raise NotShareable("XML comments")
            for el in xml.iter():
                tag = _local(el)
                if tag in {"ins","del","delText","moveFrom","moveTo","vanish","webHidden","specVanish",
                           "oleObj","object","altChunk","subDoc","hidden","trackRevisions","dataBinding","instrText","fldSimple"} or tag.endswith("PrChange"):
                    raise NotShareable("Resolve changes and remove hidden or embedded content first")
                if tag == "cNvPr" and el.get("hidden","").lower() in ("true","1","on"):
                    raise NotShareable("Hidden object")
                if tag == "Relationship":
                    reltype = el.get("Type", "").lower()
                    if reltype.endswith(("/oleobject", "/package", "/activex")):
                        raise NotShareable("Embedded object")
                    if el.get("TargetMode") == "External" and not reltype.endswith("/hyperlink"):
                        raise NotShareable("Linked object")
                if tag == "sld" and el.get("show") not in (None,"0","1","true","false"):
                    raise NotShareable("Unsupported slide visibility")


def _clean_pdf(path):
    import pymupdf
    with pymupdf.open(path) as doc:
        if not doc.is_pdf or doc.needs_pass or doc.is_repaired or not 0 < len(doc) <= 200:
            raise NotShareable("Invalid, locked or oversized PDF")
        if doc.embfile_count() or doc.get_ocgs():
            raise NotShareable("Embedded files or layers")
        for page in doc:
            if page.first_widget or any(a.type[1] in {"Redact","FileAttachment","RichMedia","Sound","Movie"}
                                        for a in page.annots()):
                raise NotShareable("Unresolved annotations or forms")
            if any(span.get("type") == 3 or span.get("opacity", 1) == 0 for span in page.get_texttrace()):
                raise NotShareable("Invisible text layer")
        with pymupdf.open() as visible:
            visible.insert_pdf(doc, links=False, annots=False, widgets=False)
            data = visible.tobytes(garbage=4, deflate=True)
    with pymupdf.open(stream=data, filetype="pdf") as check:
        if check.embfile_count() or check.get_xml_metadata() or any(
                p.first_annot or p.first_widget or p.get_links() for p in check):
            raise NotShareable("Private PDF data remains")
    return data
