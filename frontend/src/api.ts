// Cliente da API. Cookies de sessão são httpOnly; o token CSRF vai no cabeçalho em toda mutação.

export class ApiError extends Error {
  constructor(public status: number, message: string, public body?: any) {
    super(message);
  }
}

function csrfToken(): string {
  const m = document.cookie.match(/(?:^|; )bt_csrf=([^;]+)/);
  return m ? decodeURIComponent(m[1]) : "";
}

export async function api<T = any>(path: string, opts: RequestInit & { json?: unknown } = {}): Promise<T> {
  const headers = new Headers(opts.headers);
  const method = (opts.method || "GET").toUpperCase();
  if (method !== "GET") headers.set("X-CSRF-Token", csrfToken());
  let body = opts.body;
  if (opts.json !== undefined) {
    headers.set("Content-Type", "application/json");
    body = JSON.stringify(opts.json);
  }
  const res = await fetch(path, { ...opts, method, headers, body, credentials: "same-origin" });
  const data = res.headers.get("content-type")?.includes("json") ? await res.json() : null;
  if (!res.ok) {
    if (res.status === 401 && !path.startsWith("/api/auth/")) window.dispatchEvent(new Event("sessao-expirada"));
    throw new ApiError(res.status, data?.detail || `Erro ${res.status}`, data);
  }
  return data as T;
}

export interface Doc {
  id: string;
  title: string | null;
  authors: string[];
  year: number | null;
  journal: string | null;
  doi: string | null;
  language: string | null;
  language_name: string | null;
  abstract: string | null;
  tags: string[];
  page_count: number | null;
  is_scanned: boolean;
  status: "aguardando_upload" | "na_fila" | "processando" | "pronto" | "erro";
  status_detail: string | null;
  reading_status: "nao_lido" | "lendo" | "lido";
  metadata_source: string | null;
  duplicate_of: string | null;
  original_filename: string;
  file_size: number;
  created_at: string;
  annotation_counts: { autora?: number; ia?: number };
  last_job?: { kind: string; status: string; attempts: number; error: string | null } | null;
}

export interface Annotation {
  id: string;
  origin: "autora" | "ia";
  type: string;
  color: string | null;
  page: number;
  rects: number[][];
  quoted_text: string | null;
  comment: string | null;
  replies: { author: string | null; text: string | null; date: string | null }[];
  author_name: string | null;
  annotated_at: string | null;
  status: string;
  function: string | null;
  accepted_from_ai: boolean;
  from_pdf: boolean;
}

export const STATUS_LABEL: Record<Doc["status"], string> = {
  aguardando_upload: "Envio incompleto",
  na_fila: "Na fila",
  processando: "Processando",
  pronto: "Pronto",
  erro: "Erro",
};

export const READING_LABEL: Record<Doc["reading_status"], string> = {
  nao_lido: "Não lido",
  lendo: "Lendo",
  lido: "Lido",
};

export const ANNOT_LABEL: Record<string, string> = {
  highlight: "Destaque",
  underline: "Sublinhado",
  strikeout: "Tachado",
  squiggly: "Ondulado",
  note: "Nota",
  freetext: "Texto livre",
  ink: "Desenho à mão",
  ink_highlight: "Marca-texto à mão",
  passage_note: "Nota no trecho",
  square: "Retângulo",
  circle: "Círculo",
};

async function sha256Hex(file: File): Promise<string> {
  const buf = await file.arrayBuffer();
  const hash = await crypto.subtle.digest("SHA-256", buf);
  return Array.from(new Uint8Array(hash), (b) => b.toString(16).padStart(2, "0")).join("");
}

function putWithProgress(url: string, method: string, headers: Record<string, string>, file: File, onProgress: (p: number) => void) {
  return new Promise<void>((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open(method, url);
    // Envio para o próprio servidor (armazenamento local) leva o cookie e o CSRF
    if (url.startsWith("/")) {
      xhr.withCredentials = true;
      xhr.setRequestHeader("X-CSRF-Token", csrfToken());
    }
    Object.entries(headers).forEach(([k, v]) => xhr.setRequestHeader(k, v));
    xhr.upload.onprogress = (e) => e.lengthComputable && onProgress(e.loaded / e.total);
    xhr.onload = () => (xhr.status < 300 ? resolve() : reject(new ApiError(xhr.status, "Falha no envio do arquivo.")));
    xhr.onerror = () => reject(new ApiError(0, "Falha de rede durante o envio."));
    xhr.send(file);
  });
}

export type UploadStage = "hash" | "enviando" | "finalizando" | "concluido" | "duplicado" | "erro";

export async function uploadPdf(file: File, onState: (stage: UploadStage, progress: number, msg?: string, docId?: string) => void) {
  try {
    onState("hash", 0);
    const sha256 = await sha256Hex(file);
    let init: { document_id: string; upload: { url: string; method: string; headers: Record<string, string> } };
    try {
      init = await api("/api/documents/uploads", { method: "POST", json: { filename: file.name, size: file.size, sha256 } });
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) {
        onState("duplicado", 1, e.message, e.body?.document_id);
        return;
      }
      throw e;
    }
    await putWithProgress(init.upload.url, init.upload.method, init.upload.headers, file, (p) => onState("enviando", p));
    onState("finalizando", 1);
    await api(`/api/documents/${init.document_id}/upload-complete`, { method: "POST" });
    onState("concluido", 1, "Enviado. O processamento continua em segundo plano.", init.document_id);
  } catch (e) {
    onState("erro", 0, e instanceof Error ? e.message : "Erro inesperado.");
  }
}
