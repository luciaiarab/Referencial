import type { ReactNode } from "react";
import { useCallback, useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, Doc, READING_LABEL, STATUS_LABEL } from "../api";
import UploadZone from "../components/UploadZone";

interface Facets {
  languages: { code: string; name: string }[];
  year_min: number | null;
  year_max: number | null;
  tags: string[];
  authors: string[];
}

const FILTERS = ["q", "language", "year_from", "year_to", "author", "tag", "reading_status", "sort"] as const;

export default function LibraryPage() {
  const [params, setParams] = useSearchParams();
  const [docs, setDocs] = useState<Doc[]>([]);
  const [total, setTotal] = useState(0);
  const [facets, setFacets] = useState<Facets | null>(null);
  const [q, setQ] = useState(params.get("q") || "");
  const [error, setError] = useState("");

  const load = useCallback(() => {
    const qs = new URLSearchParams();
    FILTERS.forEach((k) => params.get(k) && qs.set(k, params.get(k)!));
    api<{ total: number; items: Doc[] }>(`/api/documents?${qs}`)
      .then((r) => {
        setDocs(r.items);
        setTotal(r.total);
        setError("");
      })
      .catch((e) => setError(e.message));
    api<Facets>("/api/facets").then(setFacets).catch(() => {});
  }, [params]);

  useEffect(load, [load]);

  // Atualiza enquanto houver documentos em processamento
  const pending = docs.some((d) => d.status === "na_fila" || d.status === "processando");
  useEffect(() => {
    if (!pending) return;
    const t = setInterval(load, 3000);
    return () => clearInterval(t);
  }, [pending, load]);

  function setFilter(k: string, v: string) {
    const next = new URLSearchParams(params);
    v ? next.set(k, v) : next.delete(k);
    setParams(next);
  }

  return (
    <div className="grid gap-6 lg:grid-cols-[18rem_1fr]">
      <aside className="space-y-4" aria-label="Filtros">
        <form
          role="search"
          onSubmit={(e) => {
            e.preventDefault();
            setFilter("q", q.trim());
          }}
        >
          <label htmlFor="busca" className="label">
            Buscar (título, autores, texto completo)
          </label>
          <div className="flex gap-2">
            <input id="busca" className="input" value={q} onChange={(e) => setQ(e.target.value)} placeholder="ex.: comunicacao cientifica" />
            <button className="btn-primary" type="submit">
              Buscar
            </button>
          </div>
          <p className="mt-1 text-xs text-slate-500">Acentos são ignorados. Use aspas para frases exatas.</p>
        </form>

        <Select label="Idioma" value={params.get("language") || ""} onChange={(v) => setFilter("language", v)} options={(facets?.languages || []).map((l) => [l.code, l.name])} />
        <div className="grid grid-cols-2 gap-2">
          <div>
            <label htmlFor="ano-de" className="label">Ano de</label>
            <input id="ano-de" type="number" className="input" placeholder={facets?.year_min?.toString()} value={params.get("year_from") || ""} onChange={(e) => setFilter("year_from", e.target.value)} />
          </div>
          <div>
            <label htmlFor="ano-ate" className="label">até</label>
            <input id="ano-ate" type="number" className="input" placeholder={facets?.year_max?.toString()} value={params.get("year_to") || ""} onChange={(e) => setFilter("year_to", e.target.value)} />
          </div>
        </div>
        <Select label="Autor(a)" value={params.get("author") || ""} onChange={(v) => setFilter("author", v)} options={(facets?.authors || []).map((a) => [a, a])} />
        <Select label="Tag" value={params.get("tag") || ""} onChange={(v) => setFilter("tag", v)} options={(facets?.tags || []).map((t) => [t, t])} />
        <Select label="Status de leitura" value={params.get("reading_status") || ""} onChange={(v) => setFilter("reading_status", v)} options={Object.entries(READING_LABEL)} />
        <Select label="Ordenar por" value={params.get("sort") || ""} onChange={(v) => setFilter("sort", v)} options={[["ano", "Ano"], ["titulo", "Título"]]} emptyLabel="Mais recentes / relevância" />
        {[...params.keys()].length > 0 && (
          <button className="btn-secondary w-full justify-center" onClick={() => { setParams(new URLSearchParams()); setQ(""); }}>
            Limpar filtros
          </button>
        )}
      </aside>

      <section className="space-y-4" aria-labelledby="titulo-lista">
        <UploadZone onUploaded={load} />
        <h1 id="titulo-lista" className="text-lg font-semibold">
          Documentos <span className="text-slate-500">({total})</span>
        </h1>
        {error && <p role="alert" className="text-red-700">{error}</p>}
        {docs.length === 0 && !error && <p className="text-slate-600">Nenhum documento encontrado.</p>}
        <ul className="grid gap-3 sm:grid-cols-2">
          {docs.map((d) => (
            <li key={d.id} className="rounded-lg border bg-white p-4 shadow-sm">
              <Link to={`/documentos/${d.id}`} className="font-medium hover:underline">
                {d.title || d.original_filename}
              </Link>
              <p className="mt-1 text-sm text-slate-600">
                {d.authors.join("; ") || "Autoria não identificada"}
                {d.year && ` · ${d.year}`}
              </p>
              {d.journal && <p className="text-sm italic text-slate-600">{d.journal}</p>}
              {d.status === "pronto" && (
                <Link to={`/documentos/${d.id}/ler`} className="mt-2 inline-block text-sm font-medium text-autora underline">Ler com anotações</Link>
              )}
              <div className="mt-2 flex flex-wrap gap-1.5 text-xs">
                <Badge tone={d.status === "erro" ? "red" : d.status === "pronto" ? "green" : "amber"}>{STATUS_LABEL[d.status]}</Badge>
                {d.language_name && <Badge>{d.language_name}</Badge>}
                <Badge>{READING_LABEL[d.reading_status]}</Badge>
                {d.is_scanned && <Badge tone="amber">Escaneado</Badge>}
                {d.duplicate_of && <Badge tone="amber">DOI duplicado</Badge>}
                {!!d.annotation_counts.autora && <Badge tone="autora">{d.annotation_counts.autora} minhas anotações</Badge>}
                {!!d.annotation_counts.ia && <Badge tone="ia">{d.annotation_counts.ia} sugestões da IA</Badge>}
                {d.tags.map((t) => (
                  <button key={t} type="button" onClick={() => setFilter("tag", t)} className="rounded bg-slate-100 px-1.5 py-0.5 text-slate-800 hover:underline" title="Filtrar por esta tag">
                    #{t}
                  </button>
                ))}
              </div>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}

function Select({ label, value, onChange, options, emptyLabel = "Todos" }: { label: string; value: string; onChange: (v: string) => void; options: string[][]; emptyLabel?: string }) {
  const id = "f-" + label.toLowerCase().replace(/\W+/g, "-");
  return (
    <div>
      <label htmlFor={id} className="label">{label}</label>
      <select id={id} className="input" value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">{emptyLabel}</option>
        {options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
      </select>
    </div>
  );
}

export function Badge({ children, tone = "slate" }: { children: ReactNode; tone?: string }) {
  const tones: Record<string, string> = {
    slate: "bg-slate-100 text-slate-800",
    green: "bg-green-100 text-green-900",
    amber: "bg-amber-100 text-amber-900",
    red: "bg-red-100 text-red-900",
    autora: "bg-autora-soft text-autora",
    ia: "bg-ia-soft text-ia",
  };
  return <span className={`rounded px-1.5 py-0.5 ${tones[tone]}`}>{children}</span>;
}
