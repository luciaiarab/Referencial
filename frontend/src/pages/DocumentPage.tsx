import type { ReactNode } from "react";
import { FormEvent, useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import AiPanel from "../components/AiPanel";
import DocNotes from "../components/DocNotes";
import { ANNOT_LABEL, Annotation, api, Doc, READING_LABEL, STATUS_LABEL } from "../api";
import { Badge } from "./LibraryPage";

export default function DocumentPage() {
  const { id } = useParams();
  const nav = useNavigate();
  const [doc, setDoc] = useState<Doc | null>(null);
  const [anns, setAnns] = useState<Annotation[]>([]);
  const [editing, setEditing] = useState(false);
  const [show, setShow] = useState<"ambas" | "minhas" | "ia">("ambas");
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");

  const load = useCallback(() => {
    api<Doc>(`/api/documents/${id}`).then(setDoc).catch((e) => setError(e.message));
    api<Annotation[]>(`/api/documents/${id}/annotations`).then(setAnns).catch(() => {});
  }, [id]);
  useEffect(load, [load]);

  const busy = doc?.status === "na_fila" || doc?.status === "processando";
  useEffect(() => {
    if (!busy) return;
    const t = setInterval(load, 3000);
    return () => clearInterval(t);
  }, [busy, load]);

  async function action(fn: () => Promise<any>, ok: string) {
    setError("");
    setMsg("");
    try {
      const r = await fn();
      if (r && r.id) setDoc(r);
      setMsg(ok);
      load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Erro inesperado.");
    }
  }

  async function openPdf() {
    // Abre a janela já no clique (evita bloqueio de pop-up) e depois aponta para a URL assinada de curta duração
    const w = window.open("", "_blank");
    try {
      const { url } = await api<{ url: string }>(`/api/documents/${id}/file-url`);
      if (w) w.location.href = url;
    } catch (e) {
      w?.close();
      setError(e instanceof Error ? e.message : "Não foi possível abrir o PDF.");
    }
  }

  if (error && !doc) return <p role="alert" className="text-red-700">{error}</p>;
  if (!doc) return <p role="status">Carregando…</p>;

  const mine = anns.filter((a) => a.origin === "autora");
  const ai = anns.filter((a) => a.origin === "ia");

  return (
    <article className="grid gap-6 lg:grid-cols-[1fr_22rem]">
      <div className="space-y-4">
        <header className="space-y-1">
          <h1 className="text-2xl font-semibold">{doc.title || doc.original_filename}</h1>
          <p className="text-slate-700">{doc.authors.join("; ") || "Autoria não identificada"}{doc.year && ` · ${doc.year}`}</p>
          {doc.journal && <p className="italic text-slate-600">{doc.journal}</p>}
          <div className="flex flex-wrap gap-1.5 text-xs">
            <Badge tone={doc.status === "erro" ? "red" : doc.status === "pronto" ? "green" : "amber"}>{STATUS_LABEL[doc.status]}</Badge>
            {doc.language_name && <Badge>{doc.language_name}</Badge>}
            {doc.page_count && <Badge>{doc.page_count} páginas</Badge>}
            {doc.metadata_source && <Badge>Metadados: {{ pdf: "PDF", crossref: "Crossref", manual: "editados por você" }[doc.metadata_source] || doc.metadata_source}</Badge>}
          </div>
        </header>

        {doc.status_detail && <p role="status" className="rounded bg-amber-50 p-3 text-sm text-amber-900">{doc.status_detail}</p>}
        {msg && <p role="status" className="rounded bg-green-50 p-3 text-sm text-green-900">{msg}</p>}
        {error && <p role="alert" className="rounded bg-red-50 p-3 text-sm text-red-800">{error}</p>}

        <div className="flex flex-wrap gap-2">
          <Link to={`/documentos/${doc.id}/ler`} className={`btn-primary ${doc.status !== "pronto" ? "pointer-events-none opacity-50" : ""}`} aria-disabled={doc.status !== "pronto"}>Ler com anotações</Link>
          <button className="btn-secondary" onClick={openPdf} disabled={doc.status === "aguardando_upload"}>Baixar PDF</button>
          <button className="btn-secondary" onClick={() => setEditing((v) => !v)}>{editing ? "Cancelar edição" : "Editar metadados"}</button>
          <button className="btn-secondary" disabled={!doc.doi} onClick={() => action(() => api(`/api/documents/${id}/crossref`, { method: "POST" }), "Metadados atualizados pelo Crossref.")}>Buscar no Crossref</button>
          <button className="btn-secondary" disabled={busy} onClick={() => action(() => api(`/api/documents/${id}/reprocess`, { method: "POST" }), "Reprocessamento iniciado.")}>Reprocessar</button>
          <button
            className="btn-secondary text-red-700"
            onClick={async () => {
              if (!confirm("Excluir este documento, o PDF e todas as anotações? Esta ação não pode ser desfeita.")) return;
              await action(() => api(`/api/documents/${id}`, { method: "DELETE" }), "Excluído.");
              nav("/");
            }}
          >
            Excluir
          </button>
        </div>

        {editing && <MetadataForm doc={doc} onSaved={(d) => { setDoc(d); setEditing(false); setMsg("Metadados salvos."); }} />}

        {doc.abstract && (
          <section>
            <h2 className="font-semibold">Resumo do autor</h2>
            <p className="mt-1 text-sm leading-relaxed text-slate-800">{doc.abstract}</p>
          </section>
        )}

        <DocNotes docId={doc.id} />

        <fieldset className="flex flex-wrap items-center gap-2 text-sm">
          <legend className="sr-only">Mostrar anotações por origem</legend>
          <span className="font-medium">Mostrar:</span>
          {([["ambas", "Minhas e da IA"], ["minhas", "Só as minhas"], ["ia", "Só da IA"]] as const).map(([v, l]) => (
            <label key={v} className={`cursor-pointer rounded-full border px-3 py-1 ${show === v ? "border-slate-900 bg-slate-900 text-white" : "bg-white"}`}>
              <input type="radio" name="origem" value={v} checked={show === v} onChange={() => setShow(v)} className="sr-only" />
              {l}
            </label>
          ))}
        </fieldset>

        {show !== "ia" && (
        <section aria-labelledby="minhas">
          <h2 id="minhas" className="flex items-center gap-2 font-semibold">
            <span className="inline-block h-3 w-3 rounded-full bg-autora" aria-hidden /> Minhas anotações ({mine.length})
          </h2>
          {mine.length === 0 && <p className="mt-2 text-sm text-slate-600">Nenhuma anotação encontrada neste PDF.</p>}
          <ol className="mt-2 space-y-2">
            {mine.map((a) => <AnnotationCard key={a.id} a={a} />)}
          </ol>
        </section>
        )}

        {show !== "minhas" && doc.status === "pronto" && <AiPanel docId={doc.id} suggestions={ai} onChanged={load} />}
      </div>

      <aside className="space-y-3 text-sm">
        <div className="rounded-lg border bg-white p-4">
          <h2 className="font-semibold">Leitura</h2>
          <label htmlFor="leitura" className="sr-only">Status de leitura</label>
          <select id="leitura" className="input mt-2" value={doc.reading_status} onChange={(e) => action(() => api(`/api/documents/${id}`, { method: "PATCH", json: { reading_status: e.target.value } }), "Status de leitura atualizado.")}>
            {Object.entries(READING_LABEL).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
        </div>
        <dl className="space-y-1 rounded-lg border bg-white p-4">
          <dt className="font-medium">DOI</dt>
          <dd className="break-all">{doc.doi ? <a className="underline" href={`https://doi.org/${doc.doi}`} target="_blank" rel="noreferrer noopener">{doc.doi}</a> : "—"}</dd>
          <dt className="font-medium">Arquivo</dt>
          <dd className="break-all">{doc.original_filename} ({doc.file_size < 1048576 ? `${Math.max(1, Math.round(doc.file_size / 1024))} KB` : `${(doc.file_size / 1048576).toFixed(1)} MB`})</dd>
          <dt className="font-medium">Tags</dt>
          <dd className="flex flex-wrap gap-1">
            {doc.tags.length
              ? doc.tags.map((t) => (
                  <Link key={t} to={`/?tag=${encodeURIComponent(t)}`} className="rounded bg-slate-100 px-1.5 py-0.5 hover:underline" title="Ver artigos com esta tag">
                    #{t}
                  </Link>
                ))
              : "—"}
          </dd>
          {doc.last_job?.error && (<><dt className="font-medium">Último erro</dt><dd className="text-red-800">{doc.last_job.error}</dd></>)}
        </dl>
      </aside>
    </article>
  );
}

function AnnotationCard({ a }: { a: Annotation }) {
  return (
    <li className="rounded-md border-l-4 border-autora bg-white p-3 shadow-sm">
      <div className="flex flex-wrap items-center gap-2 text-xs text-slate-600">
        <span className="inline-block h-3 w-3 rounded-sm border" style={{ background: a.color || "transparent" }} aria-label={a.color ? `Cor ${a.color}` : "Sem cor"} role="img" />
        <span>{ANNOT_LABEL[a.type] || a.type}</span>
        <span>· p. {a.page}</span>
        {a.annotated_at && <span>· {new Date(a.annotated_at).toLocaleString("pt-BR")}</span>}
        {a.accepted_from_ai && <Badge tone="ia">aceita da IA</Badge>}
      </div>
      {a.quoted_text && <blockquote className="mt-1 border-l-2 border-slate-200 pl-2 text-sm">“{a.quoted_text}”</blockquote>}
      {a.quoted_text && a.type === "ink_highlight" && (
        <p className="mt-1 text-xs text-slate-500">Marcação feita à mão: o texto é literal do PDF, mas o início e o fim seguem o traço e podem variar.</p>
      )}
      {!a.quoted_text && ["highlight", "underline", "strikeout", "squiggly", "ink_highlight"].includes(a.type) && (
        <p className="mt-1 text-xs text-amber-800">Não foi possível ler o texto sob esta marcação (área sem texto no PDF).</p>
      )}
      {a.comment && <p className="mt-1 text-sm"><span className="font-medium">Comentário:</span> {a.comment}</p>}
      {a.replies.length > 0 && (
        <ul className="mt-1 space-y-0.5 pl-4 text-sm text-slate-700">
          {a.replies.map((r, i) => <li key={i}>↳ {r.text}</li>)}
        </ul>
      )}
    </li>
  );
}

function MetadataForm({ doc, onSaved }: { doc: Doc; onSaved: (d: Doc) => void }) {
  const [f, setF] = useState({
    title: doc.title || "",
    authors: doc.authors.join("\n"),
    year: doc.year?.toString() || "",
    journal: doc.journal || "",
    doi: doc.doi || "",
    language: doc.language || "",
    tags: doc.tags.join(", "),
    abstract: doc.abstract || "",
  });
  const [error, setError] = useState("");
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });

  async function save(e: FormEvent) {
    e.preventDefault();
    try {
      const d = await api<Doc>(`/api/documents/${doc.id}`, {
        method: "PATCH",
        json: {
          title: f.title,
          authors: f.authors.split("\n").map((s) => s.trim()).filter(Boolean),
          year: f.year ? Number(f.year) : null,
          journal: f.journal,
          doi: f.doi,
          language: f.language || null,
          tags: f.tags.split(",").map((s) => s.trim()).filter(Boolean),
          abstract: f.abstract,
        },
      });
      onSaved(d);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao salvar.");
    }
  }

  return (
    <form onSubmit={save} className="space-y-3 rounded-lg border bg-white p-4">
      <Field id="m-title" label="Título"><input id="m-title" className="input" value={f.title} onChange={set("title")} /></Field>
      <Field id="m-authors" label="Autores (um por linha)"><textarea id="m-authors" rows={3} className="input" value={f.authors} onChange={set("authors")} /></Field>
      <div className="grid gap-3 sm:grid-cols-3">
        <Field id="m-year" label="Ano"><input id="m-year" type="number" className="input" value={f.year} onChange={set("year")} /></Field>
        <Field id="m-doi" label="DOI"><input id="m-doi" className="input" value={f.doi} onChange={set("doi")} /></Field>
        <Field id="m-lang" label="Idioma">
          <select id="m-lang" className="input" value={f.language} onChange={set("language")}>
            <option value="">—</option><option value="pt">Português</option><option value="en">Inglês</option><option value="es">Espanhol</option><option value="fr">Francês</option><option value="it">Italiano</option><option value="de">Alemão</option>
          </select>
        </Field>
      </div>
      <Field id="m-journal" label="Periódico"><input id="m-journal" className="input" value={f.journal} onChange={set("journal")} /></Field>
      <Field id="m-tags" label="Tags (separadas por vírgula)"><input id="m-tags" className="input" value={f.tags} onChange={set("tags")} /></Field>
      <Field id="m-abs" label="Resumo do autor"><textarea id="m-abs" rows={4} className="input" value={f.abstract} onChange={set("abstract")} /></Field>
      {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
      <button className="btn-primary" type="submit">Salvar</button>
    </form>
  );
}

function Field({ id, label, children }: { id: string; label: string; children: ReactNode }) {
  return <div><label htmlFor={id} className="label">{label}</label>{children}</div>;
}
