"""What students get when they open a lecture file: no speaker notes, hidden slides or comments."""
import io
import zipfile

import docx
import pptx
import pytest
from lxml import etree
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.opc.package import Part
from pptx.opc.packuri import PackURI

from app.education.sharing import NotShareable, student_copy

P14 = "http://schemas.microsoft.com/office/powerpoint/2010/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def all_text(data: bytes) -> str:
    """Every file inside the copy, so nothing can hide in a part PowerPoint or Word does not show."""
    saved = zipfile.ZipFile(io.BytesIO(data))
    return "\n".join(name + "\n" + saved.read(name).decode("utf-8", "ignore") for name in saved.namelist())


def make_deck(path, hidden=(1,)):
    """Three slides. Slide 1 has a button to the hidden slide 2, a comment, and is in a named section."""
    deck = pptx.Presentation()
    for n in range(3):
        slide = deck.slides.add_slide(deck.slide_layouts[1])
        slide.shapes.title.text = f"HIDDEN-TITLE-{n}" if n in hidden else f"Public {n}"
        slide.placeholders[1].text = f"Body {n}"
        slide.notes_slide.notes_text_frame.text = f"PRIVATE-NOTE-{n}"
        if n in hidden:
            slide._element.set("show", "0")
    slides = list(deck.slides)
    slides[0].shapes[1].click_action.target_slide = slides[1]
    comment = Part(PackURI("/ppt/comments/comment1.xml"),
                   "application/vnd.openxmlformats-officedocument.presentationml.comments+xml",
                   deck.part.package, b"<x>PRIVATE-COMMENT</x>")
    slides[0].part.relate_to(comment, RT.COMMENTS)
    history = Part(PackURI("/ppt/changesInfos/changesInfo1.xml"), "application/vnd.ms-powerpoint.changesinfo+xml",
                   deck.part.package, b"<x>PRIVATE-HISTORY</x>")
    deck.part.relate_to(history, "http://schemas.microsoft.com/office/2016/11/relationships/changesInfo")
    root = deck.part._element
    ids = [e.get("id") for e in root.sldIdLst]
    root.append(etree.fromstring(
        f'<p:extLst xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:p14="{P14}">'
        '<p:ext uri="{521415D9-36F7-43E2-AB2F-B90AF26B5E84}"><p14:sectionLst><p14:section name="All" id="{0}">'
        f'<p14:sldIdLst>{"".join(f"""<p14:sldId id="{i}"/>""" for i in ids)}</p14:sldIdLst>'
        '</p14:section></p14:sectionLst></p:ext></p:extLst>'))
    deck.save(path)
    return path


def test_pptx_loses_notes_hidden_slides_and_comments(tmp_path):
    path = make_deck(tmp_path / "deck.pptx")
    before = path.read_bytes()
    for private in ("PRIVATE-NOTE-0", "HIDDEN-TITLE-1", "PRIVATE-COMMENT", "PRIVATE-HISTORY"):
        assert private in all_text(before)  # the test file really holds it
    data = student_copy(path)
    assert "PRIVATE" not in all_text(data) and "HIDDEN" not in all_text(data) and "Body 1" not in all_text(data)
    slides = list(pptx.Presentation(io.BytesIO(data)).slides)
    assert [s.shapes.title.text for s in slides] == ["Public 0", "Public 2"]
    assert [s.placeholders[1].text for s in slides] == ["Body 0", "Body 2"]
    assert path.read_bytes() == before


def test_no_broken_links_are_left(tmp_path):
    """PowerPoint offers to repair a file that points to a part or slide which is gone."""
    data = student_copy(make_deck(tmp_path / "deck.pptx"))
    deck = pptx.Presentation(io.BytesIO(data))
    for part in deck.part.package.iter_parts():
        root = getattr(part, "_element", None)
        used = {v for e in root.iter() for k, v in e.attrib.items() if k.startswith("{" + R + "}")} if root is not None else set()
        assert used <= set(part.rels) | {""}
    listed = {e.get("id") for e in deck.part._element.sldIdLst}
    assert {e.get("id") for e in deck.part._element.iter(f"{{{P14}}}sldId")} == listed


def test_a_deck_with_only_hidden_slides_is_refused(tmp_path):
    with pytest.raises(NotShareable):
        student_copy(make_deck(tmp_path / "deck.pptx", hidden=(0, 1, 2)))


def test_docx_loses_comments_and_keeps_the_text(tmp_path):
    path = tmp_path / "notes.docx"
    document = docx.Document()
    paragraph = document.add_paragraph("TCP delivers data in order.")
    document.add_comment(paragraph.runs, text="PRIVATE-COMMENT", author="SECRET-AUTHOR")
    document.add_paragraph("UDP does not.")
    document.save(path)
    before = path.read_bytes()
    assert "PRIVATE-COMMENT" in all_text(before)
    data = student_copy(path)
    text = all_text(data)
    assert "PRIVATE-COMMENT" not in text and "SECRET-AUTHOR" not in text and "commentR" not in text and "word/comments" not in text
    assert [p.text for p in docx.Document(io.BytesIO(data)).paragraphs] == ["TCP delivers data in order.", "UDP does not."]
    assert path.read_bytes() == before


@pytest.mark.parametrize("name", ["deck.pptx", "notes.docx"])
def test_a_damaged_file_is_refused_not_sent(tmp_path, name):
    path = tmp_path / name
    path.write_bytes(b"PK\x03\x04 damaged")
    with pytest.raises(NotShareable):
        student_copy(path)


def test_invalid_pdf_is_refused(tmp_path):
    path = tmp_path / "a.pdf"
    path.write_bytes(b"%PDF-1.7 test")
    with pytest.raises(NotShareable):
        student_copy(path)


@pytest.mark.parametrize("ext", [".pptx", ".docx"])
def test_remove_office_metadata(tmp_path, ext):
    path = tmp_path / ("demo"+ext)
    if ext == ".pptx":
        doc = pptx.Presentation()
        doc.slides.add_slide(doc.slide_layouts[1])
    else:
        doc = docx.Document()
    doc.core_properties.author = "PRIVATE-AUTHOR"
    doc.save(path)
    assert "PRIVATE-AUTHOR" in all_text(path.read_bytes())
    assert "PRIVATE-AUTHOR" not in all_text(student_copy(path))
