import { useCallback, useEffect, useState } from "react";
import { Annotation, api } from "../api";

const FUNC_LABEL: Record<string, string> = {
  definicao_conceito: "Definição de conceito",
  argumento_central: "Argumento central",
  metodo: "Método",
  achado: "Achado",
  limitacao: "Limitação",
  citacao_reaproveitavel: "Citação reaproveitável",
};

interface AiData {
  available: boolean;
  reason: string | null;
  job: { status: string; error: string | null } | null;
  document_cost_usd: number;
  estimate: { model: string; input_tokens: number; output_tokens: number; cost_usd: number } | null;
  analysis: null | {
    model: string;
    created_at: string;
    summary: string;
    central_argument: string;
    contribution_label: string;
    concepts: { termo: string; rotulo_pt: string; definicao: string; trecho: string; pagina: number }[];
    insights: { titulo: string; explicacao: string; trecho: string | null; pagina: number | null }[];
    questions: { pergunta: string; motivo: string }[];
    discarded: { tipo: string; trecho: string; pagina: number }[];
    stats: Record<string, number>;
  };
}

const usd = (v: number) => (v < 0.01 ? `US$ ${v.toFixed(4)}` : `US$ ${v.toFixed(2)}`);

/** Análise da IA: tudo aqui tem origem "IA" (roxo), separado das anotações da autora (azul). */
export default function AiPanel({ docId, suggestions, onChanged }: { docId: string; suggestions: Annotation[]; onChanged: () => void }) {
  const [data, setData] = useState<AiData | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(() => {
    api<AiData>(`/api/documents/${docId}/ai`).then(setData).catch((e) => setError(e.message));
  }, [docId]);
  useEffect(load, [load]);

  const running = data?.job && (data.job.status === "pendente" || data.job.status === "executando");
  useEffect(() => {
    if (!running) return;
    const t = setInterval(() => {
      load();
      onChanged();
    }, 4000);
    return () => clearInterval(t);
  }, [running, load, onChanged]);

  async function run() {
    setError("");
    try {
      setData(await api<AiData>(`/api/documents/${docId}/ai/run`, { method: "POST" }));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Não foi possível iniciar a análise.");
    }
  }

  if (!data) return <p role="status" className="text-sm text-slate-600">Carregando análise da IA…</p>;
  const a = data.analysis;
  if (!data.available && !a && suggestions.length === 0) {
    return <p className="text-xs text-slate-500">Análise por IA desativada por enquanto (pode ser ativada no futuro).</p>;
  }
  const pending = suggestions.filter((s) => s.status === "sugerida");
  const reviewed = suggestions.filter((s) => s.status !== "sugerida");

  return (
    <section aria-labelledby="titulo-ia" className="space-y-4 rounded-lg border-2 border-ia/30 bg-ia-soft/40 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="titulo-ia" className="flex items-center gap-2 text-lg font-semibold text-ia">
          <span className="inline-block h-3 w-3 rounded-full bg-ia" aria-hidden /> Análise da IA
        </h2>
        <span className="text-xs text-slate-600">
          Sugestões geradas por IA ({a?.model || data.estimate?.model}). Trechos citados são verificados literalmente no PDF.
        </span>
      </div>

      {!data.available && (
        <p className="rounded bg-white p-3 text-sm text-slate-700">{data.reason} Assim que estiver configurada, a análise poderá ser gerada aqui.</p>
      )}
      {error && <p role="alert" className="rounded bg-red-50 p-2 text-sm text-red-800">{error}</p>}
      {data.job?.status === "erro" && <p role="alert" className="rounded bg-red-50 p-2 text-sm text-red-800">A última análise falhou: {data.job.error}</p>}
      {running && <p role="status" className="rounded bg-white p-3 text-sm">Analisando o texto… isso costuma levar menos de um minuto.</p>}

      {data.available && !running && (
        <div className="flex flex-wrap items-center gap-3">
          <button className="btn bg-ia text-white hover:opacity-90" onClick={run} disabled={!data.estimate}>
            {a ? "Gerar nova análise" : "Gerar análise da IA"}
          </button>
          {data.estimate && (
            <span className="text-xs text-slate-600">
              Estimativa: ~{Math.round(data.estimate.input_tokens / 1000)} mil tokens, cerca de {usd(data.estimate.cost_usd)}.
              {data.document_cost_usd > 0 && ` Gasto neste documento até agora: ${usd(data.document_cost_usd)}.`}
            </span>
          )}
        </div>
      )}

      {a && (
        <>
          <div className="space-y-2 rounded bg-white p-3">
            <p className="text-xs font-medium uppercase tracking-wide text-ia">Tipo de contribuição: {a.contribution_label}</p>
            <h3 className="font-semibold">Resumo</h3>
            <p className="text-sm leading-relaxed">{a.summary}</p>
            <h3 className="font-semibold">Argumento central</h3>
            <p className="text-sm leading-relaxed">{a.central_argument}</p>
          </div>

          {a.insights.length > 0 && (
            <div className="space-y-2 rounded bg-white p-3">
              <h3 className="font-semibold">Pontos de atenção</h3>
              <ul className="space-y-2">
                {a.insights.map((p, i) => (
                  <li key={i} className="text-sm">
                    <p className="font-medium">{p.titulo}</p>
                    <p className="text-slate-700">{p.explicacao}</p>
                    {p.trecho && <Quote text={p.trecho} page={p.pagina!} />}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {a.questions.length > 0 && (
            <div className="space-y-2 rounded bg-white p-3">
              <h3 className="font-semibold">Perguntas para a sua leitura</h3>
              <ol className="list-decimal space-y-1 pl-5 text-sm">
                {a.questions.map((q, i) => (
                  <li key={i}>
                    {q.pergunta} <span className="text-slate-600">— {q.motivo}</span>
                  </li>
                ))}
              </ol>
            </div>
          )}

          {a.concepts.length > 0 && (
            <div className="space-y-2 rounded bg-white p-3">
              <h3 className="font-semibold">Conceitos (como o autor os define)</h3>
              <ul className="space-y-3">
                {a.concepts.map((c, i) => (
                  <li key={i} className="text-sm">
                    <p>
                      <span className="font-medium">{c.rotulo_pt}</span>
                      {c.termo.toLowerCase() !== c.rotulo_pt.toLowerCase() && <span className="text-slate-600"> ({c.termo})</span>}
                    </p>
                    <p className="text-slate-700">{c.definicao}</p>
                    <Quote text={c.trecho} page={c.pagina} />
                  </li>
                ))}
              </ul>
            </div>
          )}
        </>
      )}

      {suggestions.length > 0 && (
        <div className="space-y-2">
          <h3 className="font-semibold">Destaques sugeridos ({pending.length} para revisar)</h3>
          <p className="text-xs text-slate-600">Ao aceitar, o trecho passa para “Minhas anotações”, com registro de que veio da IA.</p>
          <ol className="space-y-2">
            {pending.map((s) => <SuggestionCard key={s.id} s={s} onChanged={onChanged} />)}
          </ol>
          {reviewed.length > 0 && (
            <details className="text-sm">
              <summary className="cursor-pointer text-slate-700">Já revisados ({reviewed.length})</summary>
              <ul className="mt-2 space-y-1">
                {reviewed.map((s) => (
                  <li key={s.id} className="text-slate-600">
                    {s.status === "aceita" ? "✓ Aceito" : "✗ Rejeitado"} · p. {s.page}: “{s.quoted_text}”
                  </li>
                ))}
              </ul>
            </details>
          )}
        </div>
      )}

      {a && a.discarded.length > 0 && (
        <details className="text-xs text-slate-600">
          <summary className="cursor-pointer">
            {a.discarded.length} trecho(s) proposto(s) pela IA foram descartados por não estarem literalmente no PDF
          </summary>
          <ul className="mt-1 list-disc space-y-1 pl-5">
            {a.discarded.map((d, i) => <li key={i}>{d.tipo}, p. {d.pagina}: “{d.trecho}”</li>)}
          </ul>
        </details>
      )}
    </section>
  );
}

function Quote({ text, page }: { text: string; page: number }) {
  return (
    <blockquote className="mt-1 border-l-2 border-ia/50 pl-2 text-sm italic text-slate-800">
      “{text}” <span className="not-italic text-slate-500">(p. {page})</span>
    </blockquote>
  );
}

function SuggestionCard({ s, onChanged }: { s: Annotation; onChanged: () => void }) {
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function review(kind: "accept" | "reject") {
    setBusy(true);
    setError("");
    try {
      await api(`/api/annotations/${s.id}/${kind}`, { method: "POST", json: kind === "accept" ? { comment: note } : {} });
      onChanged();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Erro ao revisar.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <li className="rounded-md border-l-4 border-ia bg-white p-3 shadow-sm">
      <div className="flex flex-wrap items-center gap-2 text-xs text-slate-600">
        <span className="rounded bg-ia-soft px-1.5 py-0.5 text-ia">Sugestão da IA</span>
        <span>{FUNC_LABEL[s.function || ""] || s.function}</span>
        <span>· p. {s.page}</span>
      </div>
      <blockquote className="mt-1 border-l-2 border-slate-200 pl-2 text-sm">“{s.quoted_text}”</blockquote>
      {s.comment && <p className="mt-1 text-sm text-slate-700"><span className="font-medium">Por quê:</span> {s.comment}</p>}
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <label htmlFor={`nota-${s.id}`} className="sr-only">Sua nota ao aceitar</label>
        <input id={`nota-${s.id}`} className="input max-w-xs flex-1" placeholder="Sua nota (opcional)" value={note} onChange={(e) => setNote(e.target.value)} />
        <button className="btn-primary" disabled={busy} onClick={() => review("accept")}>Aceitar</button>
        <button className="btn-secondary" disabled={busy} onClick={() => review("reject")}>Rejeitar</button>
      </div>
      {error && <p role="alert" className="mt-1 text-xs text-red-700">{error}</p>}
    </li>
  );
}
