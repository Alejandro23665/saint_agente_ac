import { useState } from "react";
import gemini from "@lobehub/icons-static-svg/icons/gemini-color.svg";
import claude from "@lobehub/icons-static-svg/icons/claude-color.svg";
import openai from "@lobehub/icons-static-svg/icons/openai.svg";
import {
  ArrowRight, AudioLines, BellRing, Cable, Clock3, ContactRound,
  FileText, Images, MessagesSquare, PackageCheck, ShoppingBag, UsersRound,
} from "lucide-react";

const cases = [
  [Clock3, "Pierdo clientes por responder tarde", "Saint responde preguntas de precios y horarios incluso cuando cierras.", "Automatizar respuestas", "atencion"],
  [UsersRound, "Mi equipo responde por duplicado", "Cada conversación tiene un responsable y un historial compartido.", "Organizar mi equipo", "crm"],
  [Cable, "Necesito conectar WhatsApp a mis sistemas", "Usa los datos de tu catálogo para responder sin cambiar de aplicación.", "Conectar mi catálogo", "catalogo"],
  [ShoppingBag, "Me preguntan mucho, pero vendo poco", "Identifica las ventas pendientes y vuelve a contactar a quien mostró interés.", "Ver seguimientos", "seguimientos"],
] as const;

const features = [
  ["atencion", MessagesSquare, "Atención automática", "Responde en WhatsApp e Instagram con tus precios, horarios y condiciones de entrega."],
  ["crm", ContactRound, "CRM y equipo", "Consulta el historial de cada cliente, asigna chats y sigue cada oportunidad por etapa."],
  ["catalogo", Cable, "Catálogo conectado", "Conecta tu base de datos o carga productos y servicios directamente en Saint."],
  ["seguimientos", BellRing, "Seguimientos y campañas", "Programa recordatorios y retoma conversaciones con clientes interesados."],
  ["pdf", FileText, "Lectura de PDF", "Sube un menú o una lista de precios para que el agente consulte los detalles al responder."],
  ["voz", AudioLines, "Notas de voz", "Saint transcribe los audios y responde a la consulta sin pedirle al cliente que la escriba."],
  ["imagenes", Images, "Fotos y comprobantes", "Extrae información de las imágenes del chat para que tu equipo pueda revisar cada pago."],
  ["pedidos", PackageCheck, "Cotizaciones y pedidos", "Reúne productos, cantidades y totales en un pedido listo para confirmar."],
] as const;

export function Cases() {
  return (
    <section className="lp-block lp-wrap" id="casos">
      <div className="lp-heading">
        <span className="lp-label">Saint para tu negocio</span>
        <h2>¿Cuál describe mejor tu caso?</h2>
      </div>
      <div className="lp-scenarios">
        {cases.map(([Icon, title, text, link, target]) => (
          <a key={target} href={`#${target}`}>
            <Icon size={44} />
            <h3>«{title}»</h3>
            <p>{text}</p>
            <span>{link} <ArrowRight size={16} /></span>
          </a>
        ))}
      </div>
    </section>
  );
}

export function Features() {
  return (
    <section className="lp-wrap lp-block lp-tools" id="funciones">
      <div className="lp-heading">
        <span className="lp-label">Funciones de Saint</span>
        <h2>Del primer mensaje al pedido confirmado</h2>
        <p>Automatiza la atención al cliente y gestiona tus ventas desde un solo lugar.</p>
      </div>
      <div className="lp-feature-list">
        {features.map(([id, Icon, title, text]) => (
          <article id={id} key={id} tabIndex={-1}>
            <Icon size={23} />
            <div><h3>{title}</h3><p>{text}</p></div>
          </article>
        ))}
      </div>
    </section>
  );
}

const models = [
  {
    name: "Gemini", logo: gemini, provider: "Google", title: "Responde con tu catálogo",
    description: "Saint puede consultar tus productos y precios para contestar preguntas concretas al instante.",
    input: "¿Cuánto me salen dos hamburguesas clásicas?",
    output: "Cada una cuesta $6,50. Las dos salen en $13. ¿Las quieres para llevar?",
  },
  {
    name: "Claude", logo: claude, provider: "Anthropic", title: "Mantén el hilo de la conversación",
    description: "Con Claude, el agente puede interpretar cambios en un pedido y pedir los datos que faltan.",
    input: "Mejor solo una hamburguesa y agrégale un refresco.",
    output: "Una clásica y un refresco son $8. ¿Prefieres retirar el pedido o recibirlo a domicilio?",
  },
  {
    name: "Whisper", logo: openai, provider: "OpenAI", title: "Convierte audios en texto",
    description: "Whisper transcribe la nota de voz para que el agente pueda entender la solicitud y continuar el pedido.",
    input: "Nota de voz · 0:05",
    output: "Quiero pasar a buscar el pedido a las seis. ¿Todavía están abiertos?",
  },
];

export function ModelShowcase() {
  const [active, setActive] = useState(models[0].name);
  return (
    <section id="modelos" className="lp-wrap lp-models" data-model={active} aria-label="Modelos de inteligencia artificial">
      <div>
        <div className="lp-picker" role="group" aria-label="Ver ejemplos por modelo">
          {models.map(item => (
            <button type="button" key={item.name} aria-pressed={item.name === active}
              onClick={() => setActive(item.name)}>
              <img src={item.logo} alt="" />{item.name}
            </button>
          ))}
        </div>
        <div className="lp-model-stack">
          {models.map(model => (
            <div key={model.name} aria-hidden={model.name !== active}>
              <h2>{model.title}</h2>
              <p>{model.description}</p>
            </div>
          ))}
        </div>
      </div>
      <div className="lp-model-example lp-model-stack" aria-live="polite" aria-atomic="true">
        {models.map(model => {
          const voice = model.name === "Whisper";
          return (
            <div key={model.name} aria-hidden={model.name !== active}>
              <strong><img src={model.logo} alt="" />{model.name} · {model.provider}</strong>
              <small>Ejemplo de {voice ? "audio" : "consulta"}</small>
              <p>{voice && <AudioLines size={19} />}{model.input}</p>
              <small>{voice ? "Transcripción" : "Respuesta de Saint"}</small>
              <p>{model.output}</p>
            </div>
          );
        })}
      </div>
    </section>
  );
}
