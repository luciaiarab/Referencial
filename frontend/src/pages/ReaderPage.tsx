import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ANNOT_LABEL, Annotation, api, Doc } from "../api";
import { openPdf, PDFDoc, pdfjsLib } from "../pdf";

type Filter = { mine: boolean; ai: boolean };
interface PageSize { w: number; h: number }
interface Draft { page: number; rects: number[][]; text: string }

const ZOOMS = [0.75, 1, 1.25, 1.5, 1.75, 2];

/** Leitor: PDF.js com camada de texto (seleção) e camada de anotações (autora = azul, IA = roxo tracejado). */
export default function ReaderPage() {
  const { id } = useParams();
  const [doc, setDoc] = useState<Doc | null>(null);
  const [pdf, setPdf] = useState<PDFDoc | null>(null);
  const [sizes, setSizes] = useState<PageSize[]>([]);
  const [anns, setAnns] = useState<Annotation[]>([]);
  const [zoom, setZoom] = useState(1.25);
  const [filter, setFilter] = useState<Filter>({ mine: true, ai: true });
  const [active, setActive] = useState<string | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [error, setError] = useState("");
  const scroller = useRef<HTMLDivElement>(null);

  const loadAnns = useCallback(() => {
    api<Annotation[]>(`/api/documents/${id}/annotations`).then(setAnns).catch(() => {});
  }, [id]);

  useEffect(() => {
    let cancelled = false;
    api<Doc>(`/api/documents/${id}`).then(setDoc).catch((e) => setError(e.message));
    loadAnns();
    (async () => {
      try {
        const { url } = await api<{ url: string }>(`/api/documents/${id}/file-url`);
        const d = await openPdf(url);
        const s: PageSize[] = [];
        for (let i = 1; i <= d.numPages; i++) {
          const vp = (await d.getPage(i)).getViewport({ scale: 1 });
          s.push({ w: vp.width, h: vp.height });
        }
        if (!cancelled) {
          setPdf(d);
          setSizes(s);
        }
      } catch (e) {
        if (!cancelled) setError("Não foi possível abrir o PDF. " + (e instanceof Error ? e.message : ""));
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [id, loadAnns]);

  const visible = useMemo(
    () =>
      anns
        .filter((a) => (a.origin === "ia" ? filter.ai && a.status === "sugerida" : filter.mine))
        .sort((x, y) => x.page - y.page || (x.rects[0]?.[1] ?? 0) - (y.rects[0]?.[1] ?? 0)),
    [anns, filter],
  );

  function goTo(a: Annotation) {
    setActive(a.id);
    const el = document.getElementById(`pagina-${a.page}`);
    if (el && scroller.current && a.rects[0]) {
      const top = el.offsetTop + a.rects[0][1] * zoom - 120;
      scroller.current.scrollTo({ top, behavior: "smooth" });
    }
  }

  // Seleção de texto → rascunho de nota por trecho
  function onMouseUp() {
    const sel = window.getSelection();
    if (!sel || sel.isCollapsed || !sel.rangeCount) return;
    const range = sel.getRangeAt(0);
    const pageEl = (range.commonAncestorContainer instanceof Element ? range.commonAncestorContainer : range.commonAncestorContainer.parentElement)?.closest("[data-page]") as HTMLElement | null;
    if (!pageEl) return;
    const page = Number(pageEl.dataset.page);
    const box = pageEl.getBoundingClientRect();
    const rects: number[][] = [];
    for (const r of Array.from(range.getClientRects())) {
      if (r.width < 1 || r.height < 1) continue;
      const x0 = (r.left - box.left) / zoom, y0 = (r.top - box.top) / zoom;
      const x1 = (r.right - box.left) / zoom, y1 = (r.bottom - box.top) / zoom;
      // junta pedaços da mesma linha
      const same = rects.find((q) => Math.abs(q[1] - y0) < 3 && Math.abs(q[3] - y1) < 3);
      if (same) {
        same[0] = Math.min(same[0], x0);
        same[2] = Math.max(same[2], x1);
      } else rects.push([x0, y0, x1, y1]);
    }
    const text = sel.toString().replace(/\s+/g, " ").trim();
    if (text.length < 2 || !rects.length) return;
    setDraft({ page, rects: rects.map((r) => r.map((v) => Math.round(v * 100) / 100)), text });
  }

  if (error) return <p role="alert" className="text-red-700">{error}</p>;

  return (
    <div className="-mx-4 grid h-[calc(100vh-4.5rem)] grid-cols-1 lg:grid-cols-[1fr_24rem]">
      <div className="flex min-h-0 flex-col">
        <div className="flex flex-wrap items-center gap-2 border-b bg-white px-4 py-2 text-sm">
          <Link to={`/documentos/${id}`} className="btn-secondary">← Ficha</Link>
          <span className="truncate font-medium" title={doc?.title || ""}>{doc?.title || doc?.original_filename}</span>
          <div className="ml-auto flex items-center gap-1" role="group" aria-label="Zoom">
            <button className="btn-secondary" aria-label="Diminuir zoom" onClick={() => setZoom(ZOOMS[Math.max(0, ZOOMS.indexOf(zoom) - 1)])}>−</button>
            <span className="w-12 text-center" aria-live="polite">{Math.round(zoom * 100)}%</span>
            <button className="btn-secondary" aria-label="Aumentar zoom" onClick={() => setZoom(ZOOMS[Math.min(ZOOMS.length - 1, ZOOMS.indexOf(zoom) + 1)])}>+</button>
          </div>
        </div>
        <div ref={scroller} className="min-h-0 flex-1 overflow-auto bg-slate-200 py-4" onMouseUp={onMouseUp} onKeyUp={onMouseUp}>
          {!pdf && <p role="status" className="p-6 text-center">Carregando o PDF…</p>}
          {pdf &&
            sizes.map((s, i) => (
              <PdfPage
                key={i}
                pdf={pdf}
                pageNo={i + 1}
                size={s}
                zoom={zoom}
                anns={visible.filter((a) => a.page === i + 1)}
                active={active}
                onPick={(a) => {
                  setActive(a.id);
                  document.getElementById(`item-${a.id}`)?.scrollIntoView({ block: "nearest", behavior: "smooth" });
                }}
                draft={draft?.page === i + 1 ? draft : null}
              />
            ))}
        </div>
      </div>

      <Sidebar
        docId={id!}
        anns={visible}
        all={anns}
        filter={filter}
        setFilter={setFilter}
        active={active}
        goTo={goTo}
        draft={draft}
        clearDraft={() => {
          setDraft(null);
          window.getSelection()?.removeAllRanges();
        }}
        reload={loadAnns}
      />
    </div>
  );
}

function PdfPage({ pdf, pageNo, size, zoom, anns, active, onPick, draft }: {
  pdf: PDFDoc; pageNo: number; size: PageSize; zoom: number; anns: Annotation[]; active: string | null;
  onPick: (a: Annotation) => void; draft: Draft | null;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const textLayer = useRef<HTMLDivElement>(null);
  const [near, setNear] = useState(false);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const io = new IntersectionObserver(([e]) => e.isIntersecting && setNear(true), { rootMargin: "600px" });
    io.observe(el);
    return () => io.disconnect();
  }, []);

  useEffect(() => {
    if (!near) return;
    let cancelled = false;
    let task: { cancel: () => void } | null = null;
    (async () => {
      const page = await pdf.getPage(pageNo);
      const vp = page.getViewport({ scale: zoom });
      const dpr = window.devicePixelRatio || 1;
      const c = canvas.current!;
      c.width = Math.floor(vp.width * dpr);
      c.height = Math.floor(vp.height * dpr);
      const render = page.render({ canvasContext: c.getContext("2d")!, viewport: vp, transform: dpr !== 1 ? [dpr, 0, 0, dpr, 0, 0] : undefined });
      task = render;
      await render.promise.catch(() => {});
      if (cancelled) return;
      const tl = textLayer.current!;
      tl.replaceChildren();
      ref.current!.style.setProperty("--scale-factor", String(zoom));
      await new pdfjsLib.TextLayer({ textContentSource: page.streamTextContent(), container: tl, viewport: vp }).render();
    })();
    return () => {
      cancelled = true;
      task?.cancel();
    };
  }, [near, pdf, pageNo, zoom]);

  return (
    <div
      id={`pagina-${pageNo}`}
      ref={ref}
      data-page={pageNo}
      className="relative mx-auto mb-4 bg-white shadow"
      style={{ width: size.w * zoom, height: size.h * zoom }}
      aria-label={`Página ${pageNo}`}
    >
      <canvas ref={canvas} style={{ width: size.w * zoom, height: size.h * zoom }} aria-hidden />
      {/* Anotações abaixo da camada de texto, para não atrapalhar a seleção */}
      <div className="pointer-events-none absolute inset-0" aria-hidden>
        {anns.map((a) =>
          a.rects.map((r, k) => {
            const mineStyle = a.origin === "autora";
            return (
              <div
                key={a.id + k}
                className={`pointer-events-auto absolute cursor-pointer ${a.id === active ? "ring-2 ring-amber-500" : ""}`}
                onClick={() => onPick(a)}
                title={a.comment || a.quoted_text || ""}
                style={{
                  left: r[0] * zoom, top: r[1] * zoom, width: (r[2] - r[0]) * zoom, height: (r[3] - r[1]) * zoom,
                  background: mineStyle ? hexA(a.color || "#fde047", a.type === "underline" ? 0.12 : 0.35) : "rgba(126,34,206,0.16)",
                  borderBottom: mineStyle ? "2px solid #1d4ed8" : "2px dashed #7e22ce",
                  mixBlendMode: "multiply",
                }}
              />
            );
          }),
        )}
        {draft?.rects.map((r, k) => (
          <div key={"d" + k} className="absolute bg-amber-300/40 outline outline-2 outline-amber-500"
            style={{ left: r[0] * zoom, top: r[1] * zoom, width: (r[2] - r[0]) * zoom, height: (r[3] - r[1]) * zoom }} />
        ))}
      </div>
      <div ref={textLayer} className="textLayer" />
    </div>
  );
}

function hexA(hex: string, a: number) {
  const m = /^#([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i.exec(hex);
  if (!m) return `rgba(253,224,71,${a})`;
  return `rgba(${parseInt(m[1], 16)},${parseInt(m[2], 16)},${parseInt(m[3], 16)},${a})`;
}

function Sidebar({ docId, anns, all, filter, setFilter, active, goTo, draft, clearDraft, reload }: {
  docId: string; anns: Annotation[]; all: Annotation[]; filter: Filter; setFilter: (f: Filter) => void;
  active: string | null; goTo: (a: Annotation) => void; draft: Draft | null; clearDraft: () => void; reload: () => void;
}) {
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const mineCount = all.filter((a) => a.origin === "autora").length;
  const aiCount = all.filter((a) => a.origin === "ia" && a.status === "sugerida").length;

  async function save() {
    if (!draft) return;
    setBusy(true);
    setError("");
    try {
      await api(`/api/documents/${docId}/passage-notes`, { method: "POST", json: { page: draft.page, rects: draft.rects, quoted_text: draft.text, comment } });
      setComment("");
      clearDraft();
      reload();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Erro ao salvar.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <aside className="flex min-h-0 flex-col border-l bg-white" aria-label="Anotações do documento">
      <div className="space-y-2 border-b p-3 text-sm">
        <p className="font-medium">Mostrar no PDF</p>
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={filter.mine} onChange={(e) => setFilter({ ...filter, mine: e.target.checked })} />
          <span className="inline-block h-3 w-3 rounded-full bg-autora" aria-hidden /> Minhas ({mineCount})
        </label>
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={filter.ai} onChange={(e) => setFilter({ ...filter, ai: e.target.checked })} />
          <span className="inline-block h-3 w-3 rounded-full bg-ia" aria-hidden /> Sugestões da IA ({aiCount})
        </label>
        <p className="text-xs text-slate-500">Selecione um trecho no PDF para escrever uma nota sobre ele.</p>
      </div>

      {draft && (
        <div className="space-y-2 border-b bg-amber-50 p-3 text-sm" role="region" aria-label="Nova nota no trecho">
          <p className="font-medium">Nova nota · p. {draft.page}</p>
          <blockquote className="max-h-32 overflow-auto border-l-2 border-amber-400 pl-2 text-slate-800">“{draft.text}”</blockquote>
          <label htmlFor="nota-trecho" className="sr-only">Sua nota</label>
          <textarea id="nota-trecho" autoFocus rows={3} className="input" placeholder="Sua nota sobre este trecho" value={comment} onChange={(e) => setComment(e.target.value)} />
          {error && <p role="alert" className="text-xs text-red-700">{error}</p>}
          <div className="flex gap-2">
            <button className="btn-primary" disabled={busy} onClick={save}>Salvar nota</button>
            <button className="btn-secondary" onClick={clearDraft}>Cancelar</button>
          </div>
        </div>
      )}

      <ol className="min-h-0 flex-1 space-y-2 overflow-auto p-3">
        {anns.length === 0 && <li className="text-sm text-slate-600">Nenhuma anotação para mostrar.</li>}
        {anns.map((a) => <SideItem key={a.id} a={a} active={a.id === active} goTo={goTo} reload={reload} />)}
      </ol>
    </aside>
  );
}

function SideItem({ a, active, goTo, reload }: { a: Annotation; active: boolean; goTo: (a: Annotation) => void; reload: () => void }) {
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(a.comment || "");
  const editable = a.origin === "autora" && !a.from_pdf;
  const ia = a.origin === "ia";

  async function saveEdit() {
    await api(`/api/annotations/${a.id}`, { method: "PATCH", json: { comment: text } });
    setEditing(false);
    reload();
  }

  async function remove() {
    if (!confirm("Apagar esta nota?")) return;
    await api(`/api/annotations/${a.id}`, { method: "DELETE" });
    reload();
  }

  return (
    <li id={`item-${a.id}`} className={`rounded-md border-l-4 p-2 text-sm shadow-sm ${ia ? "border-ia bg-ia-soft/40" : "border-autora bg-white"} ${active ? "ring-2 ring-amber-500" : ""}`}>
      <button className="w-full text-left" onClick={() => goTo(a)} aria-label={`Ir para a página ${a.page}`}>
        <span className="flex flex-wrap items-center gap-1.5 text-xs text-slate-600">
          {ia ? <span className="rounded bg-ia-soft px-1 text-ia">Sugestão da IA</span> : a.color && <span className="inline-block h-2.5 w-2.5 rounded-sm border" style={{ background: a.color }} aria-hidden />}
          {ANNOT_LABEL[a.type] || a.type} · p. {a.page}
          {a.accepted_from_ai && <span className="rounded bg-ia-soft px-1 text-ia">aceita da IA</span>}
        </span>
        {a.quoted_text && <span className="mt-0.5 line-clamp-4 block text-slate-900">“{a.quoted_text}”</span>}
      </button>
      {!editing && a.comment && <p className="mt-1 text-slate-700"><span className="font-medium">{ia ? "Por quê:" : "Nota:"}</span> {a.comment}</p>}
      {editing && (
        <div className="mt-1 space-y-1">
          <label htmlFor={`ed-${a.id}`} className="sr-only">Editar nota</label>
          <textarea id={`ed-${a.id}`} rows={3} className="input" value={text} onChange={(e) => setText(e.target.value)} />
          <div className="flex gap-2">
            <button className="btn-primary" onClick={saveEdit}>Salvar</button>
            <button className="btn-secondary" onClick={() => setEditing(false)}>Cancelar</button>
          </div>
        </div>
      )}
      {editable && !editing && (
        <div className="mt-1 flex gap-3 text-xs">
          <button className="underline" onClick={() => setEditing(true)}>Editar nota</button>
          <button className="text-red-700 underline" onClick={remove}>Apagar</button>
        </div>
      )}
    </li>
  );
}
