import { createContext, useContext, lazy, Suspense, useEffect, useState, type ReactNode } from "react";
import { useLocation } from "react-router-dom";
import { api } from "../api/client";
import { useAuth } from "../auth/session";
import { Button } from "../components/Button";
import { useToast } from "../components/Toast";
import { errorText } from "../lib/useResource";

const Finder = lazy(() => import("./Finder").then((m) => ({ default: m.Finder })));
const themes = { saint: "Saint", graphite: "Grafito", petrol: "Petróleo", night: "Noche" };
interface Appearance {
  photo: string | null;
  theme: keyof typeof themes;
  compact: boolean;
}
const defaults: Appearance = { photo: null, theme: "saint", compact: false };
interface Space {
  scope: string;
  look: Appearance;
  save: (next: Appearance) => Promise<void>;
  reload: () => void;
  find: (initial?: string) => void;
  ready: boolean;
  failed: boolean;
}
const Context = createContext<Space | null>(null);
export const useSpace = () => useContext(Context)!;
export function readKey(key: string) {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}
export function remember(key: string, value: string) {
  try {
    localStorage.setItem(key, value);
  } catch {
    /* Navegación privada */
  }
}

export function Workspace({ children }: { children: ReactNode }) {
  const { session } = useAuth();
  const scope = "saint:" + session!.user.id + ":" + session!.active_tenant!.id + ":";
  const [look, setLook] = useState(defaults);
  const [ready, setReady] = useState(false);
  const [failed, setFailed] = useState(false);
  const [reloadTick, setReloadTick] = useState(0);
  const [initial, setInitial] = useState<string | null>(null);
  const { pathname } = useLocation();
  useEffect(() => {
    let live = true;
    setFailed(false);
    api<Appearance>("/auth/me/appearance")
      .then((data) => {
        if (live && data && Object.hasOwn(themes, data.theme)) {
          setLook(data);
          setReady(true);
        } else if (live) setFailed(true);
      })
      .catch(() => {
        if (live) setFailed(true);
      });
    return () => {
      live = false;
    };
  }, [reloadTick]);
  useEffect(() => {
    const root = document.documentElement;
    root.dataset.theme = look.theme;
    root.dataset.density = look.compact ? "compact" : "normal";
    return () => {
      delete root.dataset.theme;
      delete root.dataset.density;
    };
  }, [look]);
  useEffect(() => {
    const key = scope + "visits:" + pathname;
    if (pathname.split("/").length <= 3 && !/^\/(bandeja|historial|clientes)\//.test(pathname)) {
      remember(key, String(Number(readKey(key) || 0) + 1));
    }
    setInitial(null);
  }, [pathname, scope]);
  useEffect(() => {
    function key(e: KeyboardEvent) {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        if (!document.querySelector('[role="dialog"]')) setInitial("");
      }
    }
    document.addEventListener("keydown", key);
    return () => document.removeEventListener("keydown", key);
  }, []);
  async function save(next: Appearance) {
    setLook(await api<Appearance>("/auth/me/appearance", { method: "PUT", body: next }));
  }
  return (
    <Context.Provider
      value={{
        scope,
        look,
        ready,
        failed,
        save,
        reload: () => setReloadTick((n) => n + 1),
        find: (q = "") => setInitial(q),
      }}
    >
      {children}
      {initial !== null && (
        <Suspense fallback={null}>
          <Finder initial={initial} close={() => setInitial(null)} />
        </Suspense>
      )}
    </Context.Provider>
  );
}

export function AppearanceSettings() {
  const { look, ready, failed, save, reload } = useSpace();
  const [draft, setDraft] = useState(look);
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  useEffect(() => setDraft(look), [look]);
  async function photo(file: File) {
    if (!["image/png", "image/jpeg", "image/webp"].includes(file.type) || file.size > 5_242_880)
      return toast.error("Elige un JPG, PNG o WebP de hasta 5 MB.");
    setBusy(true);
    try {
      const img = await createImageBitmap(file);
      const canvas = document.createElement("canvas");
      canvas.width = canvas.height = 192;
      const size = Math.min(img.width, img.height);
      canvas
        .getContext("2d")!
        .drawImage(img, (img.width - size) / 2, (img.height - size) / 2, size, size, 0, 0, 192, 192);
      img.close();
      const photo = canvas.toDataURL("image/jpeg", 0.82);
      setDraft((prev) => ({ ...prev, photo }));
    } catch {
      toast.error("No se pudo leer la foto.");
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="card stack">
      <h2>Apariencia</h2>
      {!ready ? (
        <p>
          {failed ? (
            <>
              No se pudo cargar la apariencia.{" "}
              <button type="button" className="link-button" onClick={reload}>
                Reintentar
              </button>
            </>
          ) : (
            "Cargando apariencia…"
          )}
        </p>
      ) : (
        <>
          <div className="row" style={{ flexWrap: "wrap" }}>
            {draft.photo && (
              <img
                src={draft.photo}
                alt="Vista previa del perfil"
                width="56"
                height="56"
                style={{ borderRadius: "50%" }}
              />
            )}
            <label>
              Foto de perfil{" "}
              <input
                disabled={busy}
                type="file"
                accept="image/jpeg,image/png,image/webp"
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  if (file) void photo(file);
                  e.target.value = "";
                }}
              />
            </label>
            {draft.photo && (
              <button className="link-button" onClick={() => setDraft({ ...draft, photo: null })}>
                Quitar foto
              </button>
            )}
          </div>
          <label>
            Tema del panel
            <select
              className="input"
              value={draft.theme}
              onChange={(e) => setDraft({ ...draft, theme: e.target.value as Appearance["theme"] })}
            >
              {Object.entries(themes).map(([key, label]) => (
                <option key={key} value={key}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          <label className="check">
            <input
              type="checkbox"
              checked={draft.compact}
              onChange={(e) => setDraft({ ...draft, compact: e.target.checked })}
            />{" "}
            Vista compacta
          </label>
          <div>
            <Button
              busy={busy}
              onClick={async () => {
                setBusy(true);
                try {
                  await save(draft);
                  toast.success("Apariencia guardada");
                } catch (e) {
                  toast.error(errorText(e));
                } finally {
                  setBusy(false);
                }
              }}
            >
              Guardar apariencia
            </Button>
          </div>
        </>
      )}
    </section>
  );
}
