"""Análise de um documento pela IA (M3).

Fluxo: monta o texto das páginas (o MESMO usado na validação) → Claude com saída estruturada →
cada trecho citado é localizado literalmente no PDF; o que não for encontrado é descartado e registrado.
"""
from __future__ import annotations

import logging
import uuid
from typing import Literal

import anthropic
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import AiAnalysis, Annotation, Document, Page, UsageLog
from .locate import PageIndex, build_index, locate, prompt_text

log = logging.getLogger(__name__)

# US$ por milhão de tokens (entrada, saída). Haiku 5.5: preço maior acima de 100 mil tokens de entrada.
PRICES = {"claude-haiku-5-5": ((0.10, 0.50), (0.50, 2.50))}
LONG_PROMPT = 100_000
MAX_TOKENS = 16000
CHARS_PER_TOKEN = 3.5  # estimativa conservadora para PT/EN/ES

Funcao = Literal["definicao_conceito", "argumento_central", "metodo", "achado", "limitacao", "citacao_reaproveitavel"]
FUNCOES_PT = {
    "definicao_conceito": "Definição de conceito",
    "argumento_central": "Argumento central",
    "metodo": "Método",
    "achado": "Achado",
    "limitacao": "Limitação",
    "citacao_reaproveitavel": "Citação reaproveitável",
}


class Destaque(BaseModel):
    funcao: Funcao
    trecho: str = Field(description="Cópia EXATA, caractere a caractere, do texto da página, no idioma original. 1 a 3 frases. Sem reticências.")
    pagina: int
    justificativa: str = Field(description="Em português: por que este trecho importa para a pesquisa.")


class Conceito(BaseModel):
    termo: str = Field(description="O termo como o autor usa, no idioma original.")
    rotulo_pt: str = Field(description="O termo em português.")
    definicao: str = Field(description="Em português: como O AUTOR define ou usa o conceito (não a sua definição).")
    trecho: str = Field(description="Cópia EXATA do trecho onde o autor define/usa o conceito, no idioma original.")
    pagina: int


class PontoAtencao(BaseModel):
    titulo: str
    explicacao: str = Field(description="Em português.")
    trecho: str | None = Field(default=None, description="Opcional: cópia EXATA de um trecho que sustenta o ponto.")
    pagina: int | None = None


class Pergunta(BaseModel):
    pergunta: str
    motivo: str


class Analise(BaseModel):
    resumo: str = Field(description="Resumo em português, 5 a 8 frases.")
    argumento_central: str = Field(description="Em português, 1 a 2 frases.")
    tipo_contribuicao: Literal["teorica", "metodologica", "empirica", "revisao"]
    conceitos: list[Conceito]
    destaques: list[Destaque]
    pontos_de_atencao: list[PontoAtencao]
    perguntas: list[Pergunta]


SYSTEM = """Você é assistente de pesquisa de uma doutoranda em Design cuja tese trata da metodologia de \
comunicação científica em redes sociais em instituições de ensino e grupos de pesquisa. Você lê um artigo \
e devolve uma análise que COMPLEMENTA a leitura dela.

Regras obrigatórias:
- Escreva resumo, definições, justificativas, pontos de atenção e perguntas em português do Brasil.
- Todo campo "trecho" deve ser cópia EXATA do texto fornecido da página indicada: mesmas palavras, mesma \
pontuação, no idioma original. Não traduza, não corrija, não resuma, não use reticências, não junte \
partes separadas. Prefira trechos de 1 a 3 frases contínuas.
- "pagina" é o número do marcador [[página N]] onde o trecho está.
- Em conceitos, a definição deve ser a do AUTOR do artigo, não a sua.
- Os destaques devem acrescentar algo ao que a pesquisadora já marcou: não repita trechos que ela já destacou.
- Pontos de atenção: o que um leitor atento pode deixar passar — tensões internas, escolhas metodológicas \
e seus efeitos, limitações não declaradas, contrastes com outras abordagens, conexões com a tese dela.
- Perguntas: 3 a 6 perguntas críticas que ajudem a dialogar com o texto na tese.
- Até 12 destaques e até 8 conceitos. Qualidade acima de quantidade."""


def price(model: str, input_tokens: int, output_tokens: int) -> float:
    normal, long = PRICES.get(model, ((0.0, 0.0), (0.0, 0.0)))
    pin, pout = long if input_tokens > LONG_PROMPT else normal
    return round(input_tokens / 1e6 * pin + output_tokens / 1e6 * pout, 6)


def ai_available() -> tuple[bool, str | None]:
    s = get_settings()
    if not s.ai_enabled:
        return False, "A análise por IA está desligada nesta instalação."
    import os

    if not (os.environ.get("ANTHROPIC_API_KEY") or s.anthropic_api_key):
        return False, "A chave da API da Anthropic ainda não foi configurada."
    return True, None


def _indexes(db: Session, doc_id: uuid.UUID) -> dict[int, PageIndex]:
    pages = db.scalars(select(Page).where(Page.document_id == doc_id).order_by(Page.page_no)).all()
    return {p.page_no: build_index(p.page_no, p.words or []) for p in pages}


def build_prompt(doc: Document, indexes: dict[int, PageIndex], mine: list[Annotation]) -> str:
    head = [
        f"Título: {doc.title or doc.original_filename}",
        f"Autores: {doc.authors_text or 'não identificados'}",
        f"Ano: {doc.year or '?'} · Idioma: {doc.language or '?'}",
    ]
    marked = [f"- p.{a.page}: “{a.quoted_text}”" + (f" (comentário dela: {a.comment})" if a.comment else "")
              for a in mine if a.quoted_text][:60]
    notes = [f"- p.{a.page}: {a.comment}" for a in mine if not a.quoted_text and a.comment][:30]
    body = "\n\n".join(f"[[página {p}]]\n{prompt_text(i)}" for p, i in sorted(indexes.items()) if i.text)
    parts = ["\n".join(head)]
    parts.append("Trechos que a pesquisadora JÁ destacou (não repita; use para entender o interesse dela):\n"
                 + ("\n".join(marked) if marked else "- nenhum"))
    if notes:
        parts.append("Notas dela no documento:\n" + "\n".join(notes))
    parts.append("Texto do artigo, por página:\n\n" + body)
    return "\n\n".join(parts)


def estimate(db: Session, doc: Document) -> dict:
    indexes = _indexes(db, doc.id)
    chars = sum(len(i.text) for i in indexes.values()) + len(SYSTEM) + 3000
    tin = int(chars / CHARS_PER_TOKEN)
    tout = 5000
    model = get_settings().ai_model
    return {"model": model, "input_tokens": tin, "output_tokens": tout, "cost_usd": price(model, tin, tout)}


def _overlaps_mine(loc_page: int, rects: list[list[float]], text: str, mine: list[Annotation]) -> bool:
    for a in mine:
        if a.page != loc_page:
            continue
        # Repetido só se a marcação dela cobre a maior parte do trecho sugerido
        if a.quoted_text and (text in a.quoted_text or (a.quoted_text in text and len(a.quoted_text) >= 0.6 * len(text))):
            return True
        for r in rects:
            for m in a.rects or []:
                ix = max(0, min(r[2], m[2]) - max(r[0], m[0]))
                iy = max(0, min(r[3], m[3]) - max(r[1], m[1]))
                area = max(1e-6, (r[2] - r[0]) * (r[3] - r[1]))
                if ix * iy / area > 0.5:
                    return True
    return False


def call_model(system: str, prompt: str) -> tuple[Analise, int, int, str]:
    """Chamada isolada para facilitar testes (substituída por um falso nos testes)."""
    model = get_settings().ai_model
    client = anthropic.Anthropic(max_retries=3)
    resp = client.messages.parse(
        model=model,
        max_tokens=MAX_TOKENS,
        system=system,
        messages=[{"role": "user", "content": prompt}],
        output_format=Analise,
    )
    if resp.stop_reason == "refusal":
        raise RuntimeError("A IA recusou analisar este documento.")
    if resp.stop_reason == "max_tokens" or resp.parsed_output is None:
        raise RuntimeError("A resposta da IA veio incompleta.")
    return resp.parsed_output, resp.usage.input_tokens, resp.usage.output_tokens, model


def analyze_document(db: Session, doc_id: uuid.UUID) -> None:
    ok, why = ai_available()
    if not ok:
        raise RuntimeError(why)
    doc = db.get(Document, doc_id)
    if doc is None:
        return
    if doc.is_scanned:
        raise RuntimeError("PDF escaneado: sem texto para a IA analisar (o OCR virá numa etapa posterior).")
    indexes = _indexes(db, doc.id)
    mine = db.scalars(select(Annotation).where(Annotation.document_id == doc.id, Annotation.origin == "autora")).all()

    analysis, tin, tout, model = call_model(SYSTEM, build_prompt(doc, indexes, mine))
    cost = price(model, tin, tout)
    db.add(UsageLog(document_id=doc.id, purpose="analise", model=model, input_tokens=tin, output_tokens=tout, cost_usd=cost))

    discarded: list[dict] = []
    # Sugestões anteriores ainda pendentes são substituídas; aceitas e rejeitadas ficam (histórico).
    db.execute(delete(Annotation).where(Annotation.document_id == doc.id, Annotation.origin == "ia", Annotation.status == "sugerida"))
    previous = db.scalars(select(Annotation).where(Annotation.document_id == doc.id, Annotation.origin == "ia")).all()
    previous_texts = {a.quoted_text for a in previous}

    kept = already_mine = 0
    for d in analysis.destaques:
        loc = locate(d.trecho, indexes, d.pagina)
        if not loc:
            discarded.append({"tipo": "destaque", "funcao": d.funcao, "trecho": d.trecho, "pagina": d.pagina})
            continue
        if _overlaps_mine(loc.page, loc.rects, loc.quoted_text, mine):
            already_mine += 1
            continue
        if loc.quoted_text in previous_texts:
            continue
        previous_texts.add(loc.quoted_text)
        db.add(Annotation(
            document_id=doc.id, origin="ia", status="sugerida", type="highlight", color="#7e22ce",
            page=loc.page, rects=loc.rects, quoted_text=loc.quoted_text, comment=d.justificativa, function=d.funcao,
        ))
        kept += 1

    concepts = []
    for c in analysis.conceitos:
        loc = locate(c.trecho, indexes, c.pagina)
        if not loc:
            discarded.append({"tipo": "conceito", "termo": c.termo, "trecho": c.trecho, "pagina": c.pagina})
            continue
        concepts.append({"termo": c.termo, "rotulo_pt": c.rotulo_pt, "definicao": c.definicao,
                         "trecho": loc.quoted_text, "pagina": loc.page, "rects": loc.rects})

    insights = []
    for p in analysis.pontos_de_atencao:
        item = {"titulo": p.titulo, "explicacao": p.explicacao, "trecho": None, "pagina": None}
        if p.trecho:
            loc = locate(p.trecho, indexes, p.pagina)
            if loc:
                item.update(trecho=loc.quoted_text, pagina=loc.page)
            else:  # o ponto continua, mas sem citação (nada de paráfrase como citação)
                discarded.append({"tipo": "ponto_de_atencao", "trecho": p.trecho, "pagina": p.pagina})
        insights.append(item)

    db.add(AiAnalysis(
        document_id=doc.id, model=model, summary=analysis.resumo, central_argument=analysis.argumento_central,
        contribution_type=analysis.tipo_contribuicao, concepts=concepts, insights=insights,
        questions=[q.model_dump() for q in analysis.perguntas], discarded=discarded,
        stats={"destaques_propostos": len(analysis.destaques), "destaques_validos": kept,
               "ja_destacados_por_voce": already_mine, "descartados": len(discarded),
               "input_tokens": tin, "output_tokens": tout, "cost_usd": cost},
    ))
    db.commit()
    log.info("IA: documento %s — %d destaques válidos, %d descartados, US$ %.5f", doc.id, kept, len(discarded), cost)
