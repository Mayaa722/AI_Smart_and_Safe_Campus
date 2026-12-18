import io
import zipfile
import docx
import pymupdf
import pytest
from docx.oxml import OxmlElement
from smartcampus import ingest as ing
from smartcampus.config import load_settings
from app.education.sharing import student_copy, NotShareable
from tests.test_education_sharing import make_deck, all_text


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setattr(ing, "RUNS_DIR", tmp_path)
    monkeypatch.setattr(ing, "_convert_to_pdf", lambda *_: None)


def test_deck_evidence_and_copy(tmp_path):
    path = make_deck(tmp_path / "deck.pptx")
    doc = ing.ingest(path, load_settings())
    assert len(doc["pages"]) == 2
    for data in [str(doc["pages"]), all_text(student_copy(path))]:
        assert "Public 2" in data and "PRIVATE-" not in data and "HIDDEN-TITLE" not in data


def test_arabic_table_and_comment(tmp_path):
    path = tmp_path / "table.docx"
    word = docx.Document()
    run = word.add_paragraph().add_run("المعادلة x² + y²")
    word.add_comment(run, text="SECRET", author="SECRET")
    word.add_table(2, 2).cell(0, 0).text = "النتيجة"
    word.core_properties.author = "SECRET"
    word.save(path)
    for data in [str(ing.ingest(path, load_settings())["pages"]), all_text(student_copy(path))]:
        assert "SECRET" not in data
        assert all(t in data for t in ["المعادلة", "x² + y²", "النتيجة"])


@pytest.mark.parametrize("kind", ["hidden", "ins", "del", "embedded"])
def test_reject_both_paths(tmp_path, kind):
    path = tmp_path / "blocked.docx"
    word = docx.Document()
    p = word.add_paragraph("public")
    if kind == "hidden":
        p.add_run("SECRET").font.hidden = True
    if kind in ("ins", "del"):
        change = OxmlElement("w:" + kind)
        change.append(p.add_run("SECRET")._r)
        p._p.append(change)
    word.save(path)
    if kind == "embedded":
        with zipfile.ZipFile(path, "a") as z:
            z.writestr("word/embeddings/object.bin", b"SECRET")
    with pytest.raises(NotShareable):
        student_copy(path)
    with pytest.raises(ValueError):
        ing.ingest(path, load_settings())


def test_pdf_annotation(tmp_path):
    path = tmp_path / "page.pdf"
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        page.insert_text((70, 70), "public x+y")
        page.add_text_annot((90, 90), "SECRET")
        pdf.set_metadata({"author": "SECRET"})
        pdf.save(path)
    with pymupdf.open(stream=student_copy(path), filetype="pdf") as copy:
        assert not copy[0].first_annot and not copy.metadata["author"]
        assert "public x+y" in copy[0].get_text()
    data = str(ing.ingest(path, load_settings())["pages"])
    assert "SECRET" not in data and "public x+y" in data

