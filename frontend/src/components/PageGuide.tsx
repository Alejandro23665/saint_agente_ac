import { useEffect, useMemo, useState } from "react";
import { useLocation } from "react-router-dom";

import { Button } from "./Button";
import { Icon } from "./Icon";
import { Modal } from "./Modal";
import "./page-guide.css";

interface GuideEntry {
  id: string;
  title: string;
  summary: string;
  steps: string[];
  tips: string[];
}

const GUIDES: GuideEntry[] = [
  {
    id: "analiticas",
    title: "Analíticas comerciales",
    summary:
      "Consulta el rendimiento real de tu embudo, tiempos de respuesta, seguimientos, citas, cotizaciones y campañas sin mezclar estimaciones con ingresos reales.",
    steps: [
      "Elige el rango de fechas (o usa los accesos rápidos de 7, 30 o 90 días) y filtra por embudo, canal, responsable o agente IA.",
      "Revisa las tarjetas superiores para ver oportunidades creadas, ganadas, perdidas, valor estimado y tiempo de primera respuesta.",
      "Analiza la tabla de conversión y tiempo medio por etapa del embudo seleccionado y la evolución diaria en la zona horaria del negocio.",
      "Cambia entre «Por canal», «Por responsable» y «Por agente IA» para comparar rendimiento y revisa al final la tabla de fuentes y alcance.",
    ],
    tips: [
      "Los montos de oportunidades y cotizaciones siempre son valores estimados y no representan cobros confirmados ni facturas fiscales.",
      "En campañas de WhatsApp se separan estrictamente los estados aceptado, entregado, leído y respondido; Saint no muestra atribución causal de ventas.",
    ],
  },
  {
    id: "embudos",
    title: "Embudos de ventas",
    summary:
      "Tu pizarra de ventas en curso: separa a los clientes interesados en comprar y sigue cada venta desde la primera consulta hasta el cierre.",
    steps: [
      "Si aún no tienes uno, elige una plantilla rápida (por ejemplo «Ventas por WhatsApp») o pulsa «Nuevo embudo».",
      "Registra cada posible venta con «Nueva oportunidad» aquí, desde un chat en Conversaciones o desde la ficha de un cliente.",
      "Arrastra la tarjeta a otra columna, pulsa «Avanzar» o usa el selector «Mover etapa» conforme avanza el cliente.",
      "Cuando termine el seguimiento, márcala como «Ganada» o «Perdida» para limpiar tu tablero.",
    ],
    tips: [
      "Cada columna muestra cuántas ventas tienes en ese paso y el monto total estimado en juego.",
      "Marcar una oportunidad como ganada registra el cierre comercial, pero no confirma un pago.",
    ],
  },
  {
    id: "reglas",
    title: "Motor de reglas y acciones",
    summary:
      "Automatiza tareas repetitivas definiendo condiciones (CUANDO) y acciones controladas (ENTONCES).",
    steps: [
      "Pulsa «Nueva regla» y elige el disparador principal (intención, palabras clave, primer mensaje, inactividad, etc.).",
      "Agrega una o varias condiciones y decide si deben cumplirse todas (Y) o al menos una (O).",
      "Elige las acciones autorizadas (etiquetar, crear tarea/nota, asignar responsable, responder o transferir a asesor).",
      "Antes de activarla, usa «Simular» para comprobar si coincide sin enviar mensajes ni modificar clientes reales.",
    ],
    tips: [
      "Si marcas «Pedir confirmación humana», la acción quedará en «Registro de ejecuciones» hasta que un administrador la apruebe.",
      "Las reglas respetan siempre bajas de comunicación, bloqueos y conversaciones tomadas por humanos.",
    ],
  },
  {
    id: "calidad",
    title: "Control de calidad del agente",
    summary:
      "Prueba cómo responde tu agente antes de publicar cambios, detecta regresiones y gestiona mejoras supervisadas.",
    steps: [
      "En «Banco de pruebas», crea casos con mensajes típicos de clientes, palabras esperadas y palabras o acciones prohibidas.",
      "Pulsa «Ejecutar lote completo» para evaluar sin enviar mensajes ni afectar clientes reales.",
      "En «Evaluaciones y versiones», compara dos versiones (A vs B) para detectar regresiones y restaurar una versión anterior si hace falta.",
      "En «Calificaciones y mejoras», registra observaciones del equipo y aprueba manualmente las propuestas antes de aplicarlas.",
    ],
    tips: [
      "Los resultados deterministas se muestran separados de la evaluación opcional por juez IA.",
      "El agente nunca modifica sus instrucciones de producción por sí solo: toda mejora requiere aprobación humana.",
    ],
  },
  {
    id: "clientes",
    title: "CRM de clientes",
    summary:
      "Centraliza las fichas de todos tus contactos de WhatsApp, Instagram y registros manuales en un solo lugar.",
    steps: [
      "Usa los filtros superiores para buscar por nombre, teléfono, correo, empresa, estado comercial, responsable o etiqueta.",
      "Haz clic en un cliente para abrir su ficha: pestañas Ficha, Oportunidades, Notas, Tareas e Historial.",
      "Desde «Etiquetas y campos» (solo dueño/admin) puedes crear, renombrar o eliminar etiquetas y definir campos personalizados.",
      "En la pestaña Tareas verás en rojo las tareas vencidas para dar seguimiento a tiempo.",
    ],
    tips: [
      "El agente solo usa el primer nombre y empresa del cliente si activas explícitamente ese permiso en su ficha.",
      "Las posibles coincidencias por teléfono o correo se muestran como duplicados para revisión sin fusionarse solas.",
    ],
  },
  {
    id: "bandeja",
    title: "Conversaciones e historial",
    summary:
      "Atiende chats de WhatsApp e Instagram en tiempo real, revisa el análisis IA y coordina con tu equipo.",
    steps: [
      "Selecciona una conversación de la lista; el panel derecho muestra «Cliente» y «Análisis IA» (intención, sentimiento y resumen).",
      "Si respondes o pulsas «Tomar», el agente IA se detiene para que atiendas tú; usa «Devolver al agente» cuando termines.",
      "Desde el panel derecho puedes «Abrir ficha del cliente» o crear una «Nueva oportunidad» sin salir del chat.",
      "Presiona Ctrl+K en cualquier momento para ejecutar acciones rápidas sobre la conversación abierta.",
    ],
    tips: [
      "Si el cliente pidió dejar de recibir mensajes, la caja de respuesta se bloquea automáticamente para respetar su baja.",
    ],
  },
  {
    id: "agente",
    title: "Mi agente, conocimiento y catálogo",
    summary:
      "Configura la personalidad del agente IA, sube información real de tu negocio y administra tus productos o servicios.",
    steps: [
      "En «Personalidad», define tono, instrucciones y reglas; cada cambio guarda una versión restaurable.",
      "En «Conocimiento», sube textos o archivos (PDF, imágenes) para que el agente responda basado en información real.",
      "En «Catálogo», registra tus productos o servicios con precios exactos y moneda.",
      "Usa el simulador para probar respuestas antes de atender clientes reales.",
    ],
    tips: [
      "Carga solo información pública y verificada en el conocimiento; el agente no debe inventar precios ni confirmar pagos.",
    ],
  },
  {
    id: "ajustes",
    title: "Ajustes y cuenta",
    summary:
      "Personaliza la apariencia del panel, conecta tus canales de WhatsApp/Instagram, gestiona tu equipo y revisa consumo.",
    steps: [
      "En «Apariencia» puedes subir tu foto de perfil, elegir tema (Saint, Grafito, Petróleo o Noche) y activar vista compacta.",
      "En «Canales» vincula tu número de WhatsApp por QR o conecta tu cuenta profesional de Instagram.",
      "En «Equipo» invita asesores con enlaces de un solo uso y asigna roles (Dueño, Administrador o Agente).",
    ],
    tips: [
      "Los cambios de apariencia se guardan por usuario en tu cuenta y se aplican en todos los módulos.",
    ],
  },
  {
    id: "inicio",
    title: "Inicio de Saint",
    summary:
      "Tu centro de control rápido para retomar conversaciones, abrir módulos frecuentes y buscar cualquier pantalla.",
    steps: [
      "Usa la barra principal o presiona Ctrl+K en cualquier pantalla para buscar clientes, chats o módulos.",
      "Haz clic en «Personalizar» para fijar hasta 4 accesos frecuentes en tu barra de inicio.",
      "Retoma tus últimos chats abiertos desde «Continuar donde lo dejaste».",
    ],
    tips: [
      "Si en alguna pantalla necesitas una explicación detallada paso a paso, toca este botón «?» abajo a la izquierda.",
    ],
  },
];

function guideForPath(pathname: string): GuideEntry {
  if (pathname.startsWith("/analiticas")) return GUIDES[0];
  if (pathname.startsWith("/embudos")) return GUIDES[1];
  if (pathname.startsWith("/reglas")) return GUIDES[2];
  if (pathname.startsWith("/calidad")) return GUIDES[3];
  if (pathname.startsWith("/clientes")) return GUIDES[4];
  if (pathname.startsWith("/bandeja") || pathname.startsWith("/historial")) return GUIDES[5];
  if (pathname.startsWith("/agente")) return GUIDES[6];
  if (
    pathname.startsWith("/ajustes") ||
    pathname.startsWith("/cuenta") ||
    pathname.startsWith("/equipo") ||
    pathname.startsWith("/consumo") ||
    pathname.startsWith("/numeros")
  ) {
    return GUIDES[7];
  }
  return GUIDES[8];
}

const IDLE_NUDGE_MS = 25_000;

export function PageGuide() {
  const { pathname } = useLocation();
  const guide = useMemo(() => guideForPath(pathname), [pathname]);
  const [open, setOpen] = useState(false);
  const [nudge, setNudge] = useState(false);
  const [dismissed, setDismissed] = useState<Record<string, boolean>>({});

  useEffect(() => {
    setNudge(false);
    if (open || dismissed[guide.id]) return;

    let timer = window.setTimeout(() => setNudge(true), IDLE_NUDGE_MS);
    const reset = () => {
      window.clearTimeout(timer);
      setNudge(false);
      timer = window.setTimeout(() => setNudge(true), IDLE_NUDGE_MS);
    };

    window.addEventListener("pointerdown", reset, { passive: true });
    window.addEventListener("keydown", reset);
    return () => {
      window.clearTimeout(timer);
      window.removeEventListener("pointerdown", reset);
      window.removeEventListener("keydown", reset);
    };
  }, [guide.id, open, dismissed]);

  return (
    <>
      <div className="page-guide-dock" aria-label="Ayuda contextual de la pantalla">
        <button
          type="button"
          className="page-guide-fab"
          aria-label={`Guía de ${guide.title}`}
          title={`Cómo funciona: ${guide.title}`}
          onClick={() => {
            setNudge(false);
            setOpen(true);
          }}
        >
          <Icon name="help" size={18} />
        </button>

        {nudge && !open && (
          <div className="page-guide-nudge" role="status">
            <button
              type="button"
              className="page-guide-nudge-btn"
              onClick={() => {
                setNudge(false);
                setOpen(true);
              }}
            >
              ¿Necesitas guía en <strong>{guide.title}</strong>?
            </button>
            <button
              type="button"
              className="page-guide-nudge-close"
              aria-label="Ocultar sugerencia de guía"
              onClick={() => {
                setNudge(false);
                setDismissed((prev) => ({ ...prev, [guide.id]: true }));
              }}
            >
              <Icon name="close" size={13} />
            </button>
          </div>
        )}
      </div>

      {open && (
        <Modal title={`Guía: ${guide.title}`} wide onClose={() => setOpen(false)}>
          <div className="page-guide-body">
            <p className="page-guide-summary">{guide.summary}</p>
            <section>
              <h3>Cómo funciona paso a paso</h3>
              <ol className="page-guide-steps">
                {guide.steps.map((step, index) => (
                  <li key={index}>{step}</li>
                ))}
              </ol>
            </section>
            <section>
              <h3>Consejos clave</h3>
              <ul className="page-guide-tips">
                {guide.tips.map((tip, index) => (
                  <li key={index}>{tip}</li>
                ))}
              </ul>
            </section>
            <div className="page-guide-foot">
              <Button small onClick={() => setOpen(false)}>Entendido</Button>
            </div>
          </div>
        </Modal>
      )}
    </>
  );
}
