/** Piezas puras del conocimiento: leer un archivo de texto, sugerir el título y detectar atascos. */
import type { KnowledgeSource } from "../api/types";
import { LIMITS } from "../api/types";
import { count } from "./format";

export const MAX_FILE_BYTES = 1_000_000;
const ALLOWED = /\.(txt|md|markdown)$/i;
// PDF, Word, Excel, CSV, JSON e imágenes no se leen aquí: viajan al servidor, que extrae el texto.
export const SERVER_FILE = /\.(pdf|png|jpe?g|webp|docx|xlsx|csv|json)$/i;
const IMAGE_FILE = /\.(png|jpe?g|webp)$/i;
export const MAX_PDF_BYTES = 15 * 1024 * 1024;
export const MAX_IMAGE_BYTES = 5 * 1024 * 1024;

/** Revisa el tamaño de un archivo antes de subirlo al servidor. null si está bien. */
export function serverFileProblem(file: File): string | null {
  const image = IMAGE_FILE.test(file.name);
  if (image && file.size > MAX_IMAGE_BYTES) return "La imagen pesa más de 5 MB.";
  if (!image && file.size > MAX_PDF_BYTES) return "El archivo pesa más de 15 MB.";
  if (file.size === 0) return "El archivo está vacío.";
  return null;
}

/** "horarios_de_la_tienda.md" -> "horarios de la tienda". */
export function titleFromFilename(name: string): string {
  const base = name.replace(/\.[^.]+$/, "").replace(/[_-]+/g, " ").replace(/\s+/g, " ").trim();
  return base.slice(0, LIMITS.knowledgeTitle);
}

function readAsText(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result ?? ""));
    reader.onerror = () => reject(new Error("No pudimos leer el archivo. Prueba con otro."));
    reader.readAsText(file, "utf-8");
  });
}

/** Lee un .txt o .md en el navegador. Los errores son frases listas para mostrar. */
export async function readTextFile(file: File): Promise<{ title: string; text: string }> {
  if (!ALLOWED.test(file.name)) throw new Error("Sube un PDF, una imagen (JPG, PNG, WebP) o un texto (.txt, .md).");
  if (file.size > MAX_FILE_BYTES) throw new Error("El archivo pesa más de 1 MB. Divídelo en varios documentos.");
  const text = await readAsText(file);
  if (!text.trim()) throw new Error("El archivo está vacío.");
  if (text.length > LIMITS.knowledgeChars) {
    throw new Error(`El texto es demasiado grande (${count(text.length)} caracteres; máximo ${count(LIMITS.knowledgeChars)}).`);
  }
  return { title: titleFromFilename(file.name), text };
}

/**
 * Un documento que sigue "procesando" mucho tiempo: lo normal es que tarde segundos, así que
 * quizá no se pudo encolar. Se permite reintentar.
 */
export function isStuck(source: Pick<KnowledgeSource, "status" | "updated_at">, now: number = Date.now(), minutes = 5): boolean {
  return source.status === "processing" && now - Date.parse(source.updated_at) > minutes * 60_000;
}

export function canRetry(source: Pick<KnowledgeSource, "status" | "updated_at">, now: number = Date.now()): boolean {
  return source.status === "failed" || isStuck(source, now);
}

/** Cuántos fragmentos y de qué tamaño, en una línea. */
export function sizeLine(source: Pick<KnowledgeSource, "chunk_count" | "characters">): string {
  const chunks = source.chunk_count === 1 ? "1 fragmento" : `${count(source.chunk_count)} fragmentos`;
  return `${chunks} · ${count(source.characters)} caracteres`;
}
