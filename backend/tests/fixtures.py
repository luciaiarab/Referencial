"""Gera PDFs de teste com textos genéricos (PT, EN, ES) e anotações nativas conhecidas.

Os textos são fictícios, escritos para os testes. Nenhum PDF real é versionado.
"""
from __future__ import annotations

import pymupdf

TEXTS = {
    "pt": (
        "Comunicação científica nas redes sociais\n\n"
        "Maria Exemplo; João Fictício\n\n"
        "Resumo. Este texto genérico discute como instituições de ensino e grupos de pesquisa "
        "planejam a divulgação de resultados em plataformas digitais. A comunicação científica é "
        "entendida aqui como o conjunto de práticas que aproximam a pesquisa do público não especialista. "
        "Argumenta-se que a metodologia de publicação precisa considerar a linguagem visual, a frequência "
        "das postagens e a avaliação contínua do engajamento. DOI: 10.1234/exemplo.2023.001\n\n"
        "Palavras-chave: comunicação científica; redes sociais; divulgação científica; design.\n\n"
        "O estudo de caso envolveu três laboratórios universitários durante um semestre letivo, com "
        "observação participante e entrevistas semiestruturadas com as equipes responsáveis."
    ),
    "en": (
        "Science communication on social media platforms\n\n"
        "Alex Placeholder and Sam Sample\n\n"
        "Abstract. This generic text examines how research groups design their presence on social "
        "networks. Science communication is defined here as the deliberate translation of research "
        "findings for audiences outside academia. We argue that visual design choices shape how "
        "audiences perceive credibility, and that institutions rarely evaluate their strategies in a "
        "systematic way.\n\nKeywords: science communication, social media, Design.\n\n"
        "The sample included twelve university accounts observed over six months."
    ),
    "es": (
        "Comunicación científica en las redes sociales\n\n"
        "Lucía Ejemplo y Martín Muestra\n\n"
        "Palabras clave: comunicación científica. Redes sociales. Universidades.\n\n"
        "Resumen. Este texto genérico analiza cómo los grupos de investigación diseñan su presencia en "
        "las plataformas digitales. La comunicación científica se entiende como el proceso mediante el "
        "cual la investigación llega a públicos no especializados. Sostenemos que el diseño visual y la "
        "periodicidad de las publicaciones influyen en la confianza del público, y que pocas "
        "universidades evalúan sus estrategias de manera sistemática a lo largo del año."
    ),
}

# Trechos que serão marcados em cada idioma (devem existir literalmente no texto acima)
HIGHLIGHTS = {
    "pt": "A comunicação científica é entendida aqui como o conjunto de práticas",
    "en": "Science communication is defined here as the deliberate translation",
    "es": "La comunicación científica se entiende como el proceso",
}
UNDERLINES = {
    "pt": "linguagem visual",
    "en": "visual design choices",
    "es": "diseño visual",
}
YELLOW = (1, 0.92, 0.23)
GREEN = (0.4, 0.85, 0.4)


def make_text_pdf(lang: str, annotate: bool = True, pages: int = 2) -> bytes:
    doc = pymupdf.open()
    for i in range(pages):
        page = doc.new_page(width=595, height=842)
        title, rest = TEXTS[lang].split("\n\n", 1)
        if i == 0:
            page.insert_textbox(pymupdf.Rect(72, 50, 520, 110), title, fontsize=18, fontname="helv")
            body = rest
        else:
            body = rest.split("\n\n", 2)[-1]
        page.insert_textbox(pymupdf.Rect(72, 120, 400, 780), body, fontsize=11, fontname="helv")
    if annotate:
        p1 = doc[0]
        quads = p1.search_for(HIGHLIGHTS[lang], quads=True)
        assert quads, "trecho de destaque não encontrado no PDF gerado"
        h = p1.add_highlight_annot(quads)
        h.set_colors(stroke=YELLOW)
        h.set_info(content="Definição útil para o capítulo 1.", title="Autora", modDate="D:20240315103000-03'00'")
        h.update()
        uq = p1.search_for(UNDERLINES[lang], quads=True)
        u = p1.add_underline_annot(uq)
        u.set_colors(stroke=GREEN)
        u.update()
        note = p1.add_text_annot((500, 100), "Comparar com o texto em espanhol.")
        note.set_info(title="Autora")
        note.update()
        # resposta à nota de destaque
        reply = p1.add_text_annot((520, 120), "Resposta: ver também cap. 2.")
        reply.update()
        doc.xref_set_key(reply.xref, "IRT", f"{h.xref} 0 R")
        # destaque na página 2
        p2 = doc[1]
        q2 = p2.search_for("semestre letivo" if lang == "pt" else ("six months" if lang == "en" else "a lo largo del año"), quads=True)
        if q2:
            p2.add_highlight_annot(q2).update()
    data = doc.tobytes()
    doc.close()
    return data


def make_hyphenated_pdf() -> bytes:
    """Destaque que atravessa uma quebra de linha com hifenização ("comuni-" / "cação")."""
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((72, 100), "A pesquisa sobre comuni-", fontsize=12)
    page.insert_text((72, 116), "cação científica cresce rapidamente.", fontsize=12)
    words = page.get_text("words")
    r1 = pymupdf.Rect(next(w for w in words if w[4] == "comuni-")[:4])
    r2 = pymupdf.Rect(next(w for w in words if w[4] == "cação")[:4]) | pymupdf.Rect(next(w for w in words if w[4] == "científica")[:4])
    page.add_highlight_annot([r1, r2]).update()
    data = doc.tobytes()
    doc.close()
    return data


def make_scanned_pdf() -> bytes:
    """Só imagem, sem camada de texto."""
    src = pymupdf.open()
    sp = src.new_page(width=300, height=200)
    sp.insert_text((20, 100), "Texto rasterizado", fontsize=20)
    pix = sp.get_pixmap(dpi=72)
    src.close()
    doc = pymupdf.open()
    page = doc.new_page(width=300, height=200)
    page.insert_image(page.rect, pixmap=pix)
    data = doc.tobytes()
    doc.close()
    return data


def make_ink_pdf() -> bytes:
    """Marca-texto à mão (como o app Android do Google Drive) e um rabisco fino."""
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((72, 100), "Antes. Trecho marcado com caneta no Drive. Depois do trecho.", fontsize=12)
    words = page.get_text("words")
    x0 = next(w for w in words if w[4] == "Trecho")[0]
    x1 = next(w for w in words if w[4] == "Drive.")[2]
    y = (words[0][1] + words[0][3]) / 2
    hl = page.add_ink_annot([[(x0 + 1, y), (x1 - 1, y)]])
    hl.set_border(width=12)
    hl.set_colors(stroke=(1, 1, 0))
    hl.set_opacity(0.4)
    hl.update()
    pen = page.add_ink_annot([[(300, 300), (320, 330), (340, 300)]])
    pen.set_border(width=1)
    pen.update()
    data = doc.tobytes()
    doc.close()
    return data
