import { DragEvent, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { UploadStage, uploadPdf } from "../api";

interface Item {
  key: string;
  name: string;
  stage: UploadStage;
  progress: number;
  msg?: string;
  docId?: string;
}

const STAGE_LABEL: Record<UploadStage, string> = {
  hash: "Verificando duplicatas…",
  enviando: "Enviando",
  finalizando: "Finalizando…",
  concluido: "Enviado",
  duplicado: "Já existe",
  erro: "Erro",
};

export default function UploadZone({ onUploaded }: { onUploaded: () => void }) {
  const [items, setItems] = useState<Item[]>([]);
  const [over, setOver] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  async function handle(files: FileList | File[]) {
    const list = Array.from(files).filter((f) => f.name.toLowerCase().endsWith(".pdf"));
    const fresh = list.map((f) => ({ key: `${f.name}-${f.size}-${Math.random()}`, name: f.name, stage: "hash" as UploadStage, progress: 0 }));
    setItems((prev) => [...fresh, ...prev]);
    // Um por vez: evita estourar a memória do navegador com vários PDFs grandes
    for (let i = 0; i < list.length; i++) {
      const key = fresh[i].key;
      await uploadPdf(list[i], (stage, progress, msg, docId) =>
        setItems((prev) => prev.map((it) => (it.key === key ? { ...it, stage, progress, msg, docId } : it))),
      );
      onUploaded();
    }
  }

  function onDrop(e: DragEvent) {
    e.preventDefault();
    setOver(false);
    handle(e.dataTransfer.files);
  }

  return (
    <section aria-labelledby="titulo-upload" className="space-y-3">
      <h2 id="titulo-upload" className="sr-only">
        Importar PDFs
      </h2>
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setOver(true);
        }}
        onDragLeave={() => setOver(false)}
        onDrop={onDrop}
        className={`rounded-lg border-2 border-dashed p-6 text-center ${over ? "border-slate-900 bg-slate-100" : "border-slate-300 bg-white"}`}
      >
        <p className="text-sm text-slate-700">Arraste PDFs para cá ou</p>
        <button type="button" className="btn-primary mt-2" onClick={() => input.current?.click()}>
          Escolher arquivos
        </button>
        <input
          ref={input}
          type="file"
          accept="application/pdf,.pdf"
          multiple
          className="sr-only"
          aria-label="Escolher arquivos PDF"
          onChange={(e) => {
            if (e.target.files) handle(e.target.files);
            e.target.value = "";
          }}
        />
        <p className="mt-2 text-xs text-slate-500">Até 50 MB por arquivo. Suas anotações no PDF são importadas automaticamente.</p>
      </div>
      {items.length > 0 && (
        <ul className="space-y-2" aria-live="polite">
          {items.map((it) => (
            <li key={it.key} className="rounded border bg-white p-2 text-sm">
              <div className="flex justify-between gap-2">
                <span className="truncate font-medium">{it.name}</span>
                <span className={it.stage === "erro" ? "text-red-700" : it.stage === "duplicado" ? "text-amber-700" : "text-slate-600"}>
                  {STAGE_LABEL[it.stage]}
                  {it.stage === "enviando" && ` ${Math.round(it.progress * 100)}%`}
                </span>
              </div>
              <div className="mt-1 h-1.5 rounded bg-slate-200" role="progressbar" aria-label={`Progresso de ${it.name}`} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(it.progress * 100)}>
                <div className="h-1.5 rounded bg-slate-900 transition-all" style={{ width: `${it.progress * 100}%` }} />
              </div>
              {it.msg && (
                <p className="mt-1 text-xs text-slate-600">
                  {it.msg} {it.docId && <Link className="underline" to={`/documentos/${it.docId}`}>Abrir</Link>}
                </p>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
