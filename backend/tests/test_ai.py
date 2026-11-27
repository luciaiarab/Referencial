"""IA: localização literal de trechos, descarte do que não for literal, proveniência e revisão."""
import hashlib

import pytest
from sqlalchemy import select

from app.ai import analysis as ai
from app.ai.locate import build_index, locate
from app.extraction.keywords import find_keywords, split_keywords
from app.extraction.pdf import extract_pdf
from app.models import AiAnalysis, Annotation, UsageLog
from app.worker import run_one

from .fixtures import HIGHLIGHTS, make_hyphenated_pdf, make_text_pdf


def _indexes(data):
    ex = extract_pdf(data)
    return {p.page_no: build_index(p.page_no, p.words) for p in ex.pages}


# ---------- localização literal ----------

def test_locate_literal_spanish_with_rects():
    idx = _indexes(make_text_pdf("es", annotate=False))
    q = "Sostenemos que el diseño visual y la periodicidad de las publicaciones influyen en la confianza del público"
    loc = locate(q, idx, 1)
    assert loc and loc.page == 1 and loc.quoted_text == q
    assert len(loc.rects) >= 2  # atravessa mais de uma linha


def test_locate_corrects_wrong_page_but_never_paraphrase():
    idx = _indexes(make_text_pdf("pt", annotate=False))
    assert locate("observação participante e entrevistas semiestruturadas", idx, 1).page in (1, 2)
    # paráfrase, tradução, reticências e trechos curtos são recusados
    assert locate("A comunicação científica é definida como o conjunto de práticas", idx, 1) is None
    assert locate("Science communication is understood here as the set of practices", idx, 1) is None
    assert locate("A comunicação científica ... conjunto de práticas", idx, 1) is None
    assert locate("redes", idx, 1) is None


def test_locate_tolerates_only_explicit_normalizations():
    idx = _indexes(make_text_pdf("pt", annotate=False))
    # aspas externas e espaços extras são normalizações permitidas
    assert locate('  "A comunicação   científica é entendida aqui"  ', idx, 1) is not None
    # diferença de caixa NÃO é permitida (seria alterar o texto)
    assert locate("a comunicação científica é entendida aqui", idx, 1) is None


def test_locate_across_hyphenated_line_break():
    idx = _indexes(make_hyphenated_pdf())
    loc = locate("A pesquisa sobre comunicação científica cresce rapidamente.", idx, 1)
    assert loc and loc.quoted_text == "A pesquisa sobre comunicação científica cresce rapidamente."


# ---------- palavras-chave ----------

def test_keywords_three_languages():
    assert find_keywords([extract_pdf(make_text_pdf("pt", annotate=False)).pages[0].text]) == [
        "comunicação científica", "redes sociais", "divulgação científica", "design"]
    assert find_keywords([extract_pdf(make_text_pdf("en", annotate=False)).pages[0].text]) == [
        "science communication", "social media", "Design"]
    assert find_keywords([extract_pdf(make_text_pdf("es", annotate=False)).pages[0].text]) == [
        "comunicación científica", "Redes sociales", "Universidades"]


def test_split_keywords_rejects_junk():
    assert split_keywords("Design; https://x.org; 10 anos; UNESCO") == ["Design", "UNESCO"]
    # caso real: palavra-chave longa, ligadura tipográfica e quebra de linha com recuo
    raw = "Engajamento público com a ciência e a tecnologia; Ciência e Sociedade;\n      Divulgação cientí\ufb01ca: teoria e modelos"
    assert split_keywords(raw) == ["Engajamento público com a ciência e a tecnologia", "Ciência e Sociedade",
                                   "Divulgação científica: teoria e modelos"]


# ---------- fluxo da análise ----------

def _upload(client, data, name="doc.pdf"):
    sha = hashlib.sha256(data).hexdigest()
    init = client.post("/api/documents/uploads", json={"filename": name, "size": len(data), "sha256": sha}).json()
    client.put(init["upload"]["url"], content=data, headers=init["upload"]["headers"])
    client.post(f"/api/documents/{init['document_id']}/upload-complete")
    return init["document_id"]


def _drain(db):
    while run_one(db):
        pass


@pytest.fixture
def fake_model(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "teste")
    calls = []

    def fake(system, prompt):
        calls.append(prompt)
        return ai.Analise(
            resumo="Resumo em português.",
            argumento_central="O design visual afeta a confiança.",
            tipo_contribuicao="empirica",
            conceitos=[
                ai.Conceito(termo="comunicación científica", rotulo_pt="comunicação científica",
                            definicao="Processo pelo qual a pesquisa chega a públicos não especializados.",
                            trecho="La comunicación científica se entiende como el proceso mediante el cual la investigación llega a públicos no especializados", pagina=1),
                ai.Conceito(termo="engagement", rotulo_pt="engajamento", definicao="Inventado.",
                            trecho="el engagement es la métrica central del estudio", pagina=1),
            ],
            destaques=[
                ai.Destaque(funcao="achado", pagina=1, justificativa="Achado útil.",
                            trecho="pocas universidades evalúan sus estrategias de manera sistemática"),
                ai.Destaque(funcao="definicao_conceito", pagina=1, justificativa="Já marcado por ela.",
                            trecho=HIGHLIGHTS["es"]),
                ai.Destaque(funcao="metodo", pagina=2, justificativa="Paráfrase — deve ser descartada.",
                            trecho="Las universidades rara vez evalúan sus estrategias"),
                ai.Destaque(funcao="limitacao", pagina=1, justificativa="Página errada, texto literal.",
                            trecho="Sostenemos que el diseño visual y la periodicidad de las publicaciones influyen"),
            ],
            pontos_de_atencao=[
                ai.PontoAtencao(titulo="Amostra", explicacao="Não descreve a amostra.", trecho="texto inexistente no artigo", pagina=1),
            ],
            perguntas=[ai.Pergunta(pergunta="Como medir confiança?", motivo="Central para a tese.")],
        ), 12000, 3000, "claude-haiku-5-5"

    monkeypatch.setattr(ai, "call_model", fake)
    return calls


def test_analysis_keeps_only_literal_quotes(client, db, fake_model):
    did = _upload(client, make_text_pdf("es"))
    _drain(db)  # extração + IA automática
    assert len(fake_model) == 1
    assert "La comunicación científica se entiende" in fake_model[0]  # destaque dela vai no prompt

    r = client.get(f"/api/documents/{did}/ai").json()
    a = r["analysis"]
    assert a["summary"] == "Resumo em português." and a["contribution_label"] == "Empírica"
    assert [c["termo"] for c in a["concepts"]] == ["comunicación científica"]  # o inventado caiu
    assert a["insights"][0]["trecho"] is None  # ponto mantido, citação removida
    assert a["stats"]["destaques_validos"] == 2 and a["stats"]["ja_destacados_por_voce"] == 1
    assert {d["tipo"] for d in a["discarded"]} == {"destaque", "conceito", "ponto_de_atencao"}
    assert r["document_cost_usd"] == pytest.approx(12000 / 1e6 * 0.10 + 3000 / 1e6 * 0.50)

    sug = client.get(f"/api/documents/{did}/annotations", params={"origin": "ia"}).json()
    assert len(sug) == 2 and all(s["status"] == "sugerida" and s["rects"] for s in sug)
    pages_text = " ".join(extract_pdf(make_text_pdf("es")).pages[0].text.split())
    for s in sug:  # 100% dos destaques exibidos são localizáveis no texto extraído
        assert s["quoted_text"] in pages_text
    assert db.scalar(select(UsageLog.cost_usd)) > 0


def test_accept_and_reject_keep_provenance(client, db, fake_model):
    did = _upload(client, make_text_pdf("es"))
    _drain(db)
    s1, s2 = client.get(f"/api/documents/{did}/annotations", params={"origin": "ia"}).json()
    r = client.post(f"/api/annotations/{s1['id']}/accept", json={"comment": "Usar no cap. 2"})
    assert r.status_code == 200
    assert client.post(f"/api/annotations/{s1['id']}/accept").status_code == 409  # não aceita duas vezes
    assert client.post(f"/api/annotations/{s2['id']}/reject").status_code == 200
    mine = client.get(f"/api/documents/{did}/annotations", params={"origin": "autora"}).json()
    acc = [m for m in mine if m["accepted_from_ai"]]
    assert len(acc) == 1 and acc[0]["quoted_text"] == s1["quoted_text"] and acc[0]["comment"] == "Usar no cap. 2"
    native = next(m for m in mine if not m["accepted_from_ai"] and m["type"] == "highlight")
    assert client.post(f"/api/annotations/{native['id']}/accept").status_code == 409  # só IA é revisável
    statuses = {a["id"]: a["status"] for a in client.get(f"/api/documents/{did}/annotations", params={"origin": "ia"}).json()}
    assert statuses == {s1["id"]: "aceita", s2["id"]: "rejeitada"}
    # reanalisar não duplica: o rejeitado não volta, o aceito não é ressugerido
    client.post(f"/api/documents/{did}/ai/run")
    _drain(db)
    ia = client.get(f"/api/documents/{did}/annotations", params={"origin": "ia"}).json()
    assert sorted(a["status"] for a in ia) == ["aceita", "rejeitada"]
    assert len(db.scalars(select(AiAnalysis)).all()) == 2


def test_ai_without_key_does_not_break_document(client, db, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    did = _upload(client, make_text_pdf("pt"))
    _drain(db)
    assert client.get(f"/api/documents/{did}").json()["status"] == "pronto"
    r = client.get(f"/api/documents/{did}/ai").json()
    assert r["available"] is False and "chave" in r["reason"]
    assert client.post(f"/api/documents/{did}/ai/run").status_code == 409


def test_keywords_become_tags_without_removing_manual_ones(client, db, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    did = _upload(client, make_text_pdf("pt"))
    _drain(db)
    assert client.get(f"/api/documents/{did}").json()["tags"] == sorted(
        ["comunicação científica", "redes sociais", "divulgação científica", "design"])
    client.patch(f"/api/documents/{did}", json={"tags": ["cap1", "design"]})
    client.post(f"/api/documents/{did}/reprocess")
    _drain(db)
    tags = client.get(f"/api/documents/{did}").json()["tags"]
    assert "cap1" in tags and "redes sociais" in tags
    # tag compartilhada entre idiomas diferentes é a mesma quando só muda acento/caixa
    did_en = _upload(client, make_text_pdf("en"))
    _drain(db)
    assert client.get("/api/documents", params={"tag": "design"}).json()["total"] == 2
