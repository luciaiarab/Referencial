// Configuração do PDF.js (worker servido pela própria aplicação; sem eval, compatível com a CSP).
import * as pdfjsLib from "pdfjs-dist";
import workerUrl from "pdfjs-dist/build/pdf.worker.min.mjs?url";
import "pdfjs-dist/web/pdf_viewer.css";

pdfjsLib.GlobalWorkerOptions.workerSrc = workerUrl;

export async function openPdf(url: string) {
  // O link assinado vale poucos minutos: baixamos o arquivo inteiro de uma vez (sem pedidos parciais depois).
  return pdfjsLib.getDocument({ url, isEvalSupported: false, disableRange: true, disableStream: true }).promise;
}

export { pdfjsLib };
export type PDFDoc = Awaited<ReturnType<typeof openPdf>>;
