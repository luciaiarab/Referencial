"""Fluxo completo: upload → fila → extração → listagem, busca sem acento, duplicatas, edição."""
import hashlib

from app.worker import run_one

from .fixtures import HIGHLIGHTS, make_scanned_pdf, make_text_pdf


def upload(client, data: bytes, name: str = "doc.pdf") -> str:
    sha = hashlib.sha256(data).hexdigest()
    r = client.post("/api/documents/uploads", json={"filename": name, "size": len(data), "sha256": sha})
    assert r.status_code == 200, r.text
    init = r.json()
    up = init["upload"]
    assert client.request(up["method"], up["url"], content=data, headers=up["headers"]).status_code == 200
    assert client.post(f"/api/documents/{init['document_id']}/upload-complete").json()["status"] == "na_fila"
    return init["document_id"]


def drain(db):
    while run_one(db):
        pass


def test_upload_extract_and_list(client, db):
    ids = {lang: upload(client, make_text_pdf(lang), f"{lang}.pdf") for lang in ("pt", "en", "es")}
    drain(db)
    for lang, did in ids.items():
        d = client.get(f"/api/documents/{did}").json()
        assert d["status"] == "pronto", d
        assert d["language"] == lang
        assert d["page_count"] == 2
        assert d["annotation_counts"] == {"autora": 4}  # destaque p1, sublinhado, nota, destaque p2
        anns = client.get(f"/api/documents/{did}/annotations", params={"origin": "autora"}).json()
        assert all(a["origin"] == "autora" for a in anns)
        h = next(a for a in anns if a["type"] == "highlight" and a["page"] == 1)
        assert h["quoted_text"] == HIGHLIGHTS[lang]
        assert h["comment"] == "Definição útil para o capítulo 1."
        assert client.get(f"/api/documents/{did}/annotations", params={"origin": "ia"}).json() == []
    pt = client.get(f"/api/documents/{ids['pt']}").json()
    assert pt["doi"] == "10.1234/exemplo.2023.001"
    lst = client.get("/api/documents").json()
    assert lst["total"] == 3


def test_search_ignores_accents(client, db):
    upload(client, make_text_pdf("pt"), "pt.pdf")
    upload(client, make_text_pdf("es"), "es.pdf")
    drain(db)
    # "comunicacao" sem acento encontra "comunicação"; "investigacion" encontra "investigación"
    r = client.get("/api/documents", params={"q": "comunicacao cientifica"}).json()
    assert r["total"] >= 1
    r = client.get("/api/documents", params={"q": "investigacion"}).json()
    assert r["total"] == 1 and r["items"][0]["language"] == "es"
    # termo que só existe no corpo do texto (página), não nos metadados
    r = client.get("/api/documents", params={"q": "semiestruturadas"}).json()
    assert r["total"] == 1


def test_filters(client, db):
    upload(client, make_text_pdf("pt"), "pt.pdf")
    upload(client, make_text_pdf("en"), "en.pdf")
    drain(db)
    assert client.get("/api/documents", params={"language": "en"}).json()["total"] == 1
    f = client.get("/api/facets").json()
    assert {l["code"] for l in f["languages"]} == {"pt", "en"}


def test_duplicate_hash_rejected_before_upload(client, db):
    data = make_text_pdf("pt")
    upload(client, data)
    sha = hashlib.sha256(data).hexdigest()
    r = client.post("/api/documents/uploads", json={"filename": "copia.pdf", "size": len(data), "sha256": sha})
    assert r.status_code == 409
    assert "já está na biblioteca" in r.json()["detail"]


def test_duplicate_doi_flagged(client, db):
    a = upload(client, make_text_pdf("pt", annotate=True), "a.pdf")
    b = upload(client, make_text_pdf("pt", annotate=False), "b.pdf")  # arquivo diferente, mesmo DOI
    drain(db)
    d = client.get(f"/api/documents/{b}").json()
    assert d["duplicate_of"] == a
    assert "mesmo DOI" in d["status_detail"]


def test_hash_mismatch_rejected(client):
    data = make_text_pdf("en")
    sha = hashlib.sha256(b"outro conteudo").hexdigest()
    init = client.post("/api/documents/uploads", json={"filename": "x.pdf", "size": len(data), "sha256": sha}).json()
    client.put(init["upload"]["url"], content=data, headers=init["upload"]["headers"])
    r = client.post(f"/api/documents/{init['document_id']}/upload-complete")
    assert r.status_code == 422


def test_scanned_warning(client, db):
    did = upload(client, make_scanned_pdf(), "scan.pdf")
    drain(db)
    d = client.get(f"/api/documents/{did}").json()
    assert d["is_scanned"] is True
    assert "escaneado" in d["status_detail"]


def test_manual_edit_survives_reprocess(client, db):
    did = upload(client, make_text_pdf("en"))
    drain(db)
    r = client.patch(f"/api/documents/{did}", json={"title": "Título editado", "authors": ["Fulana de Tal"], "tags": ["cap1"], "reading_status": "lido"})
    assert r.status_code == 200
    assert r.json()["metadata_source"] == "manual"
    client.post(f"/api/documents/{did}/reprocess")
    drain(db)
    d = client.get(f"/api/documents/{did}").json()
    assert d["title"] == "Título editado" and d["authors"] == ["Fulana de Tal"]
    assert d["tags"] == ["cap1"] and d["reading_status"] == "lido"
    assert d["annotation_counts"] == {"autora": 4}  # reextração não duplica anotações
    assert client.get("/api/documents", params={"tag": "cap1"}).json()["total"] == 1
    assert client.get("/api/documents", params={"author": "Fulana de Tal"}).json()["total"] == 1


def test_rejects_non_pdf_and_too_large(client):
    r = client.post("/api/documents/uploads", json={"filename": "x.docx", "size": 10, "sha256": "a" * 64})
    assert r.status_code == 422
    r = client.post("/api/documents/uploads", json={"filename": "x.pdf", "size": 10**10, "sha256": "a" * 64})
    assert r.status_code == 413


def test_delete_document(client, db):
    did = upload(client, make_text_pdf("es"))
    drain(db)
    assert client.delete(f"/api/documents/{did}").status_code == 200
    assert client.get(f"/api/documents/{did}").status_code == 404


def test_provenance_constraint_in_database(db):
    """A base recusa misturar origem e status (ex.: anotação 'autora' com status 'sugerida')."""
    import uuid

    import pytest
    from sqlalchemy.exc import IntegrityError

    from app.models import Annotation, Document

    d = Document(id=uuid.uuid4(), file_hash="f" * 64, storage_key="k", file_size=1, original_filename="x.pdf",
                 status="pronto", reading_status="nao_lido", is_scanned=False)
    db.add(d)
    db.commit()
    db.add(Annotation(document_id=d.id, origin="autora", status="sugerida", type="highlight", page=1, rects=[]))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()
    db.add(Annotation(document_id=d.id, origin="outra", status="ativa", type="highlight", page=1, rects=[]))
    with pytest.raises(IntegrityError):
        db.commit()
