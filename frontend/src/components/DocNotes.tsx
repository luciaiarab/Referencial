import { FormEvent, useCallback, useEffect, useState } from "react";
import { api } from "../api";

interface Note { id: string; body: string; created_at: string; updated_at: string }

/** Notas livres da autora sobre o documento inteiro. */
export default function DocNotes({ docId }: { docId: string }) {
  const [notes, setNotes] = useState<Note[]>([]);
  const [body, setBody] = useState("");
  const [editing, setEditing] = useState<string | null>(null);
  const [editText, setEditText] = useState("");
  const [error, setError] = useState("");

  const load = useCallback(() => {
    api<Note[]>(`/api/documents/${docId}/notes`).then(setNotes).catch((e) => setError(e.message));
  }, [docId]);
  useEffect(load, [load]);

  async function add(e: FormEvent) {
    e.preventDefault();
    if (!body.trim()) return;
    try {
      await api(`/api/documents/${docId}/notes`, { method: "POST", json: { body } });
      setBody("");
      load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao salvar a nota.");
    }
  }

  async function save(id: string) {
    await api(`/api/notes/${id}`, { method: "PATCH", json: { body: editText } });
    setEditing(null);
    load();
  }

  async function remove(id: string) {
    if (!confirm("Apagar esta nota?")) return;
    await api(`/api/notes/${id}`, { method: "DELETE" });
    load();
  }

  return (
    <section aria-labelledby="titulo-notas" className="space-y-2">
      <h2 id="titulo-notas" className="flex items-center gap-2 font-semibold">
        <span className="inline-block h-3 w-3 rounded-full bg-autora" aria-hidden /> Minhas notas sobre o texto ({notes.length})
      </h2>
      <form onSubmit={add} className="space-y-2">
        <label htmlFor="nova-nota" className="sr-only">Nova nota sobre o documento</label>
        <textarea id="nova-nota" rows={3} className="input" placeholder="Escreva uma nota livre sobre este texto (ideias, ligações com a tese, críticas…)" value={body} onChange={(e) => setBody(e.target.value)} />
        <button type="submit" className="btn-primary" disabled={!body.trim()}>Adicionar nota</button>
      </form>
      {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
      <ul className="space-y-2">
        {notes.map((n) => (
          <li key={n.id} className="rounded-md border-l-4 border-autora bg-white p-3 text-sm shadow-sm">
            {editing === n.id ? (
              <div className="space-y-1">
                <label htmlFor={`n-${n.id}`} className="sr-only">Editar nota</label>
                <textarea id={`n-${n.id}`} rows={4} className="input" value={editText} onChange={(e) => setEditText(e.target.value)} />
                <div className="flex gap-2">
                  <button className="btn-primary" onClick={() => save(n.id)}>Salvar</button>
                  <button className="btn-secondary" onClick={() => setEditing(null)}>Cancelar</button>
                </div>
              </div>
            ) : (
              <>
                <p className="whitespace-pre-wrap">{n.body}</p>
                <div className="mt-1 flex gap-3 text-xs text-slate-600">
                  <span>{new Date(n.updated_at).toLocaleString("pt-BR")}</span>
                  <button className="underline" onClick={() => { setEditing(n.id); setEditText(n.body); }}>Editar</button>
                  <button className="text-red-700 underline" onClick={() => remove(n.id)}>Apagar</button>
                </div>
              </>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}
