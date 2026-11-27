"""Notas livres por documento e notas por trecho criadas na plataforma (M2)."""
from app.worker import run_one

from .fixtures import make_text_pdf
from .test_ai import _upload


def _ready(client, db, lang="pt"):
    did = _upload(client, make_text_pdf(lang))
    while run_one(db):
        pass
    return did


def test_document_notes_crud(client, db):
    did = _ready(client, db)
    n = client.post(f"/api/documents/{did}/notes", json={"body": "  Ligar com o capítulo 2.  "}).json()
    assert n["body"] == "Ligar com o capítulo 2."
    assert client.post(f"/api/documents/{did}/notes", json={"body": "   "}).status_code == 422
    assert client.patch(f"/api/notes/{n['id']}", json={"body": "Ligar com o capítulo 3."}).json()["body"] == "Ligar com o capítulo 3."
    assert [x["body"] for x in client.get(f"/api/documents/{did}/notes").json()] == ["Ligar com o capítulo 3."]
    assert client.delete(f"/api/notes/{n['id']}").status_code == 200
    assert client.get(f"/api/documents/{did}/notes").json() == []


def test_passage_note_is_mine_survives_reprocess_and_is_editable(client, db):
    did = _ready(client, db)
    r = client.post(f"/api/documents/{did}/passage-notes", json={
        "page": 1, "rects": [[72, 120, 300, 135]], "quoted_text": "Comunicação  científica\nnas redes", "comment": "Ver Bueno (2010)."})
    assert r.status_code == 200, r.text
    nid = r.json()["id"]
    client.post(f"/api/documents/{did}/reprocess")
    while run_one(db):
        pass
    mine = client.get(f"/api/documents/{did}/annotations", params={"origin": "autora"}).json()
    note = next(a for a in mine if a["id"] == nid)
    assert note["type"] == "passage_note" and note["from_pdf"] is False
    assert note["quoted_text"] == "Comunicação científica nas redes" and note["comment"] == "Ver Bueno (2010)."
    assert client.patch(f"/api/annotations/{nid}", json={"comment": "Ver Bueno (2010), p. 3."}).status_code == 200
    # anotações que vieram do PDF não podem ser alteradas nem apagadas pela plataforma
    native = next(a for a in mine if a["from_pdf"])
    assert client.patch(f"/api/annotations/{native['id']}", json={"comment": "x"}).status_code == 409
    assert client.delete(f"/api/annotations/{native['id']}").status_code == 409
    assert client.delete(f"/api/annotations/{nid}").status_code == 200


def test_passage_note_validation(client, db):
    did = _ready(client, db)
    ok = {"page": 1, "rects": [[72, 120, 300, 135]], "quoted_text": "trecho"}
    assert client.post(f"/api/documents/{did}/passage-notes", json={**ok, "page": 99}).status_code == 422
    assert client.post(f"/api/documents/{did}/passage-notes", json={**ok, "rects": [[300, 120, 72, 135]]}).status_code == 422
    assert client.post(f"/api/documents/{did}/passage-notes", json={**ok, "rects": [[72, 120, 3000, 135]]}).status_code == 422
    assert client.post(f"/api/documents/{did}/passage-notes", json={**ok, "color": "red;"}).status_code == 422
    assert client.post(f"/api/documents/{did}/passage-notes", json={**ok, "quoted_text": ""}).status_code == 422
