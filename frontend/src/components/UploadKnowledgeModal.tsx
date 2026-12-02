import { useRef, useState } from "react";
import type { ChangeEvent, FormEvent } from "react";

import type { KnowledgeUpload } from "../api/types";
import { LIMITS } from "../api/types";
import { readTextFile, SERVER_FILE, serverFileProblem, titleFromFilename } from "../lib/knowledge";
import { errorText } from "../lib/useResource";
import { Alert } from "./Alert";
import { Button } from "./Button";
import { TextArea, TextField } from "./Field";
import { Modal } from "./Modal";

/**
 * Subir conocimiento: pegar un texto o cargar un .txt / .md. Hasta 200 000 caracteres.
 * Un título repetido reemplaza al documento anterior cuando el nuevo queda listo.
 */
export function UploadKnowledgeModal({
  onUpload,
  onUploadFile,
  onClose,
}: {
  onUpload: (title: string, text: string) => Promise<KnowledgeUpload>;
  onUploadFile: (file: File, title: string) => Promise<KnowledgeUpload>;
  onClose: () => void;
}) {
  const picker = useRef<HTMLInputElement>(null);
  const [title, setTitle] = useState("");
  const [text, setText] = useState("");
  const [file, setFile] = useState<File | null>(null); // PDF o imagen: la lee el servidor
  const [fileError, setFileError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const cleanTitle = title.trim();
  const tooLong = text.length > LIMITS.knowledgeChars;
  const ready = cleanTitle.length > 0 && (file !== null || (text.trim().length > 0 && !tooLong));

  async function pick(event: ChangeEvent<HTMLInputElement>) {
    const chosen = event.target.files?.[0];
    event.target.value = ""; // para poder elegir el mismo archivo otra vez
    if (!chosen) return;
    setFileError(null);
    try {
      if (SERVER_FILE.test(chosen.name)) {
        const problem = serverFileProblem(chosen);
        if (problem) throw new Error(problem);
        setFile(chosen);
        setText("");
        setTitle((current) => current.trim() || titleFromFilename(chosen.name));
        return;
      }
      const loaded = await readTextFile(chosen);
      setFile(null);
      setText(loaded.text);
      setTitle((current) => current.trim() || loaded.title);
    } catch (e) {
      setFileError(e instanceof Error ? e.message : "No pudimos leer el archivo.");
    }
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!ready || busy) return;
    setBusy(true);
    setError(null);
    try {
      if (file) await onUploadFile(file, cleanTitle);
      else await onUpload(cleanTitle, text);
      onClose();
    } catch (e) {
      setError(errorText(e));
      setBusy(false);
    }
  }

  return (
    <Modal
      title="Subir conocimiento"
      wide
      onClose={onClose}
      dismissable={!busy}
      footer={
        <>
          <Button variant="secondary" onClick={onClose} disabled={busy}>
            Cancelar
          </Button>
          <Button type="submit" form="subir-conocimiento" busy={busy} disabled={!ready}>
            Subir
          </Button>
        </>
      }
    >
      <form id="subir-conocimiento" className="stack" onSubmit={(e) => void submit(e)}>
        <Alert kind="warn" title="Sube solo información pública del negocio">
          Horarios, productos, precios, políticas. El contenido (también el de PDFs e imágenes) se le manda a OpenRouter
          (Google) para leerlo y calcular los embeddings: nunca subas datos de clientes ni claves.
        </Alert>
        {error && (
          <Alert kind="error" title="No se pudo subir">
            {error}
          </Alert>
        )}
        {fileError && (
          <Alert kind="error" title="No pudimos usar ese archivo">
            {fileError}
          </Alert>
        )}

        <TextField
          label="Título"
          placeholder="Horarios y ubicación"
          hint="Si subes otro texto con el mismo título, reemplaza al anterior cuando el nuevo esté listo."
          value={title}
          maxLength={LIMITS.knowledgeTitle}
          onChange={(e) => setTitle(e.target.value)}
          data-autofocus
        />

        <div className="row">
          <Button variant="secondary" small icon="upload" onClick={() => picker.current?.click()}>
            Cargar un archivo (PDF, imagen o texto)
          </Button>
          <input
            ref={picker}
            type="file"
            className="visually-hidden"
            accept=".pdf,.png,.jpg,.jpeg,.webp,.txt,.md,.markdown,application/pdf,image/*,text/plain,text/markdown"
            aria-label="Elegir un archivo"
            tabIndex={-1}
            onChange={(e) => void pick(e)}
          />
          <span className="muted">o pega el texto aquí abajo</span>
        </div>

        {file ? (
          <div className="file-chip" role="status">
            <span>
              <strong>{file.name}</strong> · {(file.size / 1024).toLocaleString("es", { maximumFractionDigits: 0 })} KB
              <small className="muted"> Se leerá en el servidor al subirlo.</small>
            </span>
            <Button variant="ghost" small onClick={() => setFile(null)} disabled={busy}>
              Quitar
            </Button>
          </div>
        ) : (
          <TextArea
            label="Texto"
            rows={12}
            counter
            limit={LIMITS.knowledgeChars}
            value={text}
            error={tooLong ? `Pasa del máximo de ${LIMITS.knowledgeChars.toLocaleString("es")} caracteres. Divídelo en varios documentos.` : null}
            onChange={(e) => setText(e.target.value)}
          />
        )}
      </form>
    </Modal>
  );
}
