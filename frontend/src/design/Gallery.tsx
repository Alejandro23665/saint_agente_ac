import { useState } from "react";
import { createRoot } from "react-dom/client";
import { Alert } from "../components/Alert";
import { Button } from "../components/Button";
import { EmptyState, Spinner, StatusPill } from "../components/Feedback";
import { SelectField, Switch, TextArea, TextField } from "../components/Field";
import { Logo } from "../components/Logo";
import { Modal } from "../components/Modal";
import { ToastProvider, useToast } from "../components/Toast";
import "../styles.css";
import "./gallery.css";

const themes = { saint: "Saint", graphite: "Grafito", petrol: "Petróleo", night: "Noche" };
const colors = [
  ["navy", "Títulos"], ["intense", "Acción"], ["electric", "Foco"],
  ["cyan", "Cian"], ["violet", "Violeta"], ["ice", "Selección"],
];
const orders = [
  ["014", "Sabor de Casa", "Por verificar", "warn", "14,50"],
  ["013", "Tienda Centro", "Confirmado", "success", "42,00"],
  ["012", "Taller Norte", "En preparación", "ice", "108,90"],
] as const;
const views = ["Pedidos", "Cargando", "Sin datos", "Error"];

export function Gallery() {
  const toast = useToast();
  const [view, setView] = useState(views[0]);
  const [name, setName] = useState("Sabor de Casa");
  const [text, setText] = useState("¡Hola! ¿Qué te gustaría pedir hoy?");
  const [channel, setChannel] = useState("WhatsApp");
  const [active, setActive] = useState(true);
  const [confirm, setConfirm] = useState(false);
  const [theme, setTheme] = useState("saint");
  const valid = !!name.trim();
  return (
    <div className="gallery">
      <header>
        <div className="gallery-width">
          <div className="gallery-brand"><Logo width={84} /></div>
          <div className="segmented" role="group" aria-label="Tema visual">
            {Object.entries(themes).map(([key, label]) => (
              <button key={key} aria-pressed={theme === key} onClick={() => {
                document.documentElement.dataset.theme = key;
                setTheme(key);
              }}>{label}</button>
            ))}
          </div>
        </div>
      </header>
      <main className="gallery-width">
        <div className="page-head page-head-row">
          <div>
            <h1>Sistema de diseño</h1>
            <p>Prueba los componentes del panel con datos de ejemplo.</p>
          </div>
          <Button variant="secondary" icon="refresh" onClick={() => {
            setName("Sabor de Casa");
            setText("¡Hola! ¿Qué te gustaría pedir hoy?");
            setActive(true);
            setChannel("WhatsApp");
            setView(views[0]);
            toast.success("Ejemplos restablecidos");
          }}>Restablecer</Button>
        </div>
        <section className="gallery-palette" aria-label="Paleta del tema">
          {colors.map(([token, title]) => (
            <div key={token}>
              <span style={{ background: "var(--" + token + ")" }} />
              <strong>{title}</strong><code>--{token}</code>
            </div>
          ))}
        </section>
        <div className="gallery-layout">
          <section className="card">
            <div className="card-head">
              <h2>Configuración del agente</h2>
              <StatusPill tone={active ? "success" : "muted"} dot>{active ? "Activo" : "Pausado"}</StatusPill>
            </div>
            <TextField label="Nombre del negocio" value={name} onChange={e => setName(e.target.value)}
              hint="Aparece en el saludo del agente." error={valid ? null : "Escribe el nombre del negocio."} />
            <SelectField label="Canal" value={channel} onChange={e => setChannel(e.target.value)}>
              <option>WhatsApp</option><option>Instagram</option>
            </SelectField>
            <TextArea label="Mensaje de bienvenida" value={text} onChange={e => setText(e.target.value)} counter maxLength={180} />
            <Switch label="Respuestas automáticas" hint="Solo se aplica a este ejemplo." checked={active} onChange={setActive} />
            <div className="card-actions">
              <Button icon="check" disabled={!valid} onClick={() => setConfirm(true)}>Guardar cambios</Button>
              <Button variant="ghost" onClick={() => setName("")}>Probar error</Button>
            </div>
          </section>
          <div className="stack">
            <section className="card">
              <h2>Vista de pedidos</h2>
              <div className="segmented" role="group" aria-label="Estado de la tabla">
                {views.map(label => <button key={label} aria-pressed={view === label}
                  onClick={() => setView(label)}>{label}</button>)}
              </div>
              {view === "Pedidos" && (
                <div className="table-wrap" role="region" aria-label="Pedidos de ejemplo" tabIndex={0}>
                  <table className="matrix">
                    <thead><tr><th>Pedido</th><th>Cliente</th><th>Estado</th><th className="numeric">Total</th></tr></thead>
                    <tbody>{orders.map(([id, customer, status, tone, total]) => (
                      <tr key={id}>
                        <td>#{id}</td><td>{customer}</td><td><StatusPill tone={tone} dot>{status}</StatusPill></td>
                        <td className="numeric">${total}</td>
                      </tr>
                    ))}</tbody>
                  </table>
                </div>
              )}
              {view === "Cargando" && <div className="center-box"><Spinner label="Cargando pedidos" /></div>}
              {view === "Sin datos" && <EmptyState icon="package" title="Sin pedidos en este estado"
                action={<Button variant="secondary" small onClick={() => setView("Pedidos")}>Ver todos</Button>}>
                Prueba con otro filtro.
              </EmptyState>}
              {view === "Error" && <Alert kind="error" title="No se pudieron cargar los pedidos">
                <button className="link-button" onClick={() => setView("Pedidos")}>Reintentar</button>
              </Alert>}
            </section>
            <section className="card">
              <h2>Acciones y avisos</h2>
              <div className="row">
                <Button small onClick={() => toast.success("Cambios guardados")}>Guardar</Button>
                <Button small variant="secondary" onClick={() => toast.show("Vista previa local")}>Vista previa</Button>
                <Button small variant="danger" onClick={() => toast.error("Error de ejemplo")}>Simular fallo</Button>
                <Button small busy>Guardando</Button>
                <Button small disabled>Desactivado</Button>
              </div>
              <Alert kind="warn" title="Pago pendiente">Verifica el pago antes de confirmar el pedido.</Alert>
              <Alert kind="info" title="Modo de prueba">Los cambios se descartan al recargar esta página.</Alert>
            </section>
          </div>
        </div>
      </main>
      {confirm && <Modal title="Revisar cambios" onClose={() => setConfirm(false)}
        footer={<>
          <Button variant="secondary" onClick={() => setConfirm(false)}>Cancelar</Button>
          <Button onClick={() => { setConfirm(false); toast.success("Ejemplo guardado en esta vista"); }}>Confirmar</Button>
        </>}>
        <p>Las respuestas automáticas de <strong>{name}</strong> quedarán {active ? "activadas" : "pausadas"} para {channel} en la vista previa.</p>
      </Modal>}
    </div>
  );
}

createRoot(document.getElementById("root")!).render(<ToastProvider><Gallery /></ToastProvider>);
