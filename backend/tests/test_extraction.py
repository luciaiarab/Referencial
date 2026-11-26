"""Extração de anotações nativas, texto, idioma, metadados e detecção de escaneado."""
import pytest

from app.extraction.crossref import parse_crossref
from app.extraction.language import detect_language
from app.extraction.metadata import clean_doi, guess_metadata
from app.extraction.pdf import extract_pdf, parse_pdf_date
from app.extraction.text import normalize_for_match

from .fixtures import HIGHLIGHTS, UNDERLINES, make_hyphenated_pdf, make_ink_pdf, make_scanned_pdf, make_text_pdf


@pytest.mark.parametrize("lang", ["pt", "en", "es"])
def test_highlight_text_page_color_comment(lang):
    ex = extract_pdf(make_text_pdf(lang))
    hl = [a for a in ex.annotations if a.type == "highlight" and a.page == 1]
    assert len(hl) == 1
    h = hl[0]
    assert h.quoted_text == HIGHLIGHTS[lang]
    assert h.color == "#ffeb3b"
    assert h.comment == "Definição útil para o capítulo 1."
    assert h.author_name == "Autora"
    assert h.annotated_at is not None and h.annotated_at.year == 2024 and h.annotated_at.utcoffset().total_seconds() == -3 * 3600
    assert h.rects and all(len(r) == 4 for r in h.rects)


@pytest.mark.parametrize("lang", ["pt", "en", "es"])
def test_underline_note_reply_and_second_page(lang):
    ex = extract_pdf(make_text_pdf(lang))
    und = [a for a in ex.annotations if a.type == "underline"]
    assert [u.quoted_text for u in und] == [UNDERLINES[lang]]
    notes = [a for a in ex.annotations if a.type == "note"]
    assert [n.comment for n in notes] == ["Comparar com o texto em espanhol."]
    assert notes[0].quoted_text is None
    h = next(a for a in ex.annotations if a.type == "highlight" and a.page == 1)
    assert [r["text"] for r in h.replies] == ["Resposta: ver também cap. 2."]
    assert any(a.page == 2 and a.type == "highlight" for a in ex.annotations)


def test_highlight_across_hyphenated_line_break():
    ex = extract_pdf(make_hyphenated_pdf())
    (h,) = ex.annotations
    assert h.quoted_text == "comunicação científica"


def test_text_per_page_with_coordinates():
    ex = extract_pdf(make_text_pdf("pt", annotate=False))
    assert ex.page_count == 2
    p = ex.pages[0]
    assert "Comunicação científica" in p.text
    x0, y0, x1, y1, word, *_ = p.words[0]
    assert x1 > x0 and y1 > y0 and isinstance(word, str)
    assert not ex.is_scanned


def test_scanned_pdf_detected():
    ex = extract_pdf(make_scanned_pdf())
    assert ex.is_scanned
    assert ex.scanned_pages == [1]


@pytest.mark.parametrize("lang", ["pt", "en", "es"])
def test_language_detection(lang):
    ex = extract_pdf(make_text_pdf(lang, annotate=False))
    assert detect_language(ex.pages[0].text) == lang


def test_doi_and_title_guess():
    ex = extract_pdf(make_text_pdf("pt", annotate=False))
    g = guess_metadata(ex.metadata, [p.text for p in ex.pages], ex.first_page_dict)
    assert g["doi"] == "10.1234/exemplo.2023.001"
    assert g["title"]


def test_clean_doi_variants():
    assert clean_doi("https://doi.org/10.1000/ABC.123.") == "10.1000/abc.123"
    assert clean_doi("doi: 10.1000/x(1)") == "10.1000/x(1)"  # parêntese balanceado faz parte do DOI
    assert clean_doi("10.1000/x).") == "10.1000/x"


def test_pdf_date_parsing():
    d = parse_pdf_date("D:20231201080910Z")
    assert (d.year, d.month, d.day, d.hour) == (2023, 12, 1, 8)
    assert parse_pdf_date("lixo") is None


def test_normalize_for_match():
    assert normalize_for_match("eﬃciência  “citada”\nem comuni-\ncação") == 'eﬃciência "citada" em comunicação'.replace("ﬃ", "ffi")


def test_parse_crossref():
    msg = {
        "title": ["Comunicación científica"],
        "subtitle": ["un estudio"],
        "author": [{"given": "Lucía", "family": "Ejemplo"}],
        "container-title": ["Revista Genérica"],
        "published-print": {"date-parts": [[2021, 5]]},
        "abstract": "<jats:p>Resumen: Texto.</jats:p>",
        "language": "es",
    }
    out = parse_crossref(msg)
    assert out["title"] == "Comunicación científica: un estudio"
    assert out["authors"] == ["Lucía Ejemplo"]
    assert out["year"] == 2021 and out["journal"] == "Revista Genérica"
    assert out["abstract"] == "Texto."
    assert out["language"] == "es"


def test_freehand_highlighter_ink_reads_text_under_stroke():
    """Marca-texto do app do Google Drive é gravado como Ink; lemos o texto sob o traço."""
    ex = extract_pdf(make_ink_pdf())
    hl = [a for a in ex.annotations if a.type == "ink_highlight"]
    assert [a.quoted_text for a in hl] == ["Trecho marcado com caneta no Drive."]
    assert hl[0].color == "#ffff00"
    pen = [a for a in ex.annotations if a.type == "ink"]
    assert len(pen) == 1 and pen[0].quoted_text is None
