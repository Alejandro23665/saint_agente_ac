/**
 * Datos, textos exactos y escenarios interactivos de la landing page de Saint Agente IA.
 */
import type { IconName } from "../components/Icon";

export interface HeroChatMessage {
  sender: "client" | "agent";
  text: string;
  list?: string[];
}

export interface HeroScenario {
  id: string;
  label: string;
  initials: string;
  business: string;
  orderNumber: string;
  items: { qty: string; price: string }[];
  delivery: string;
  messages: HeroChatMessage[];
}

export const HERO_SCENARIOS: HeroScenario[] = [
  {
    id: "comida",
    label: "Comida",
    initials: "SC",
    business: "Sabor de Casa",
    orderNumber: "#0014",
    items: [
      { qty: "2 × Hamburguesa clásica", price: "$13,00" },
      { qty: "1 × Refresco 1 L", price: "$1,50" },
    ],
    delivery: "Delivery · Av. Bolívar, edificio Sol, piso 3",
    messages: [
      { sender: "client", text: "Hola, buenas noches. ¿Qué tienen hoy para cenar?" },
      {
        sender: "agent",
        text: "¡Buenas noches! Hoy tenemos esto en el menú. ¿Qué se te antoja?",
        list: [
          "Hamburguesa clásica · $6,50",
          "Pepito de pollo · $7,00",
          "Tequeños (12 und.) · $5,00",
          "Refresco 1 L · $1,50",
        ],
      },
      { sender: "client", text: "Mándame 2 hamburguesas y un refresco grande a la casa, porfa" },
      {
        sender: "agent",
        text: "¡Con gusto! 2 hamburguesas clásicas y un refresco de 1 L. ¿A qué dirección te lo llevamos?",
      },
      { sender: "client", text: "Av. Bolívar, edificio Sol, piso 3" },
    ],
  },
  {
    id: "limpieza",
    label: "Limpieza",
    initials: "LB",
    business: "Limpio Brillo",
    orderNumber: "#0082",
    items: [
      { qty: "2 × Galón de cloro", price: "$6,00" },
      { qty: "1 × Desinfectante lavanda 4 L", price: "$4,50" },
    ],
    delivery: "Retiro en tienda · Sucursal Centro",
    messages: [
      { sender: "client", text: "Buenas, ¿tienen cloro y desinfectante por galón?" },
      {
        sender: "agent",
        text: "¡Hola! Sí tenemos disponibles por galón:",
        list: [
          "Galón de cloro · $3,00",
          "Desinfectante lavanda 4 L · $4,50",
          "Jabón líquido 4 L · $6,00",
        ],
      },
      { sender: "client", text: "Apártame 2 de cloro y 1 desinfectante para retirar hoy" },
      {
        sender: "agent",
        text: "¡Listo! Total: $10,50. Te lo apartamos en Sucursal Centro. ¿Me confirmas tu nombre?",
      },
    ],
  },
  {
    id: "carniceria",
    label: "Carnicería",
    initials: "CE",
    business: "Carnes El Llano",
    orderNumber: "#0109",
    items: [
      { qty: "2 kg × Solomo de cuerito", price: "$18,00" },
      { qty: "1 kg × Chorizo parrillero", price: "$7,50" },
    ],
    delivery: "Delivery · Urb. Los Naranjos, casa 12",
    messages: [
      { sender: "client", text: "Hola, ¿a cómo está el kilo de solomo y tienen chorizo parrillero?" },
      {
        sender: "agent",
        text: "¡Hola! Hoy tenemos cortes frescos:",
        list: [
          "Solomo de cuerito · $9,00 / kg",
          "Punta trasera · $10,50 / kg",
          "Chorizo parrillero · $7,50 / kg",
        ],
      },
      { sender: "client", text: "Envíame 2 kilos de solomo y 1 de chorizo a Los Naranjos, casa 12" },
      {
        sender: "agent",
        text: "Anotado: total $25,50. Te envío los datos de Pago Móvil para confirmar tu despacho.",
      },
    ],
  },
  {
    id: "repuestos",
    label: "Repuestos",
    initials: "AR",
    business: "AutoRepuestos Sur",
    orderNumber: "#0215",
    items: [
      { qty: "1 × Kit pastillas de freno", price: "$28,00" },
      { qty: "1 × Filtro de aceite", price: "$7,00" },
    ],
    delivery: "Envío nacional · MRW Oficina Este",
    messages: [
      { sender: "client", text: "Buenas, ¿tienen pastillas de freno delanteras para Corolla 2015?" },
      {
        sender: "agent",
        text: "¡Hola! Sí las tenemos disponibles en inventario:",
        list: ["Kit pastillas delanteras · $28,00", "Filtro de aceite original · $7,00"],
      },
      { sender: "client", text: "Me llevo las pastillas y el filtro, envío por MRW" },
      {
        sender: "agent",
        text: "¡Perfecto! Total $35,00. ¿A qué oficina MRW te lo enviamos?",
      },
    ],
  },
];

export const COMPARISON_ROWS = [
  {
    manualTitle: "Los mensajes y audios se acumulan",
    manualDesc: "En horas pico o fuera de horario, los clientes esperan y se van a la competencia.",
    saintDesc: "Responde texto, notas de voz, fotos y documentos al instante por WhatsApp e Instagram.",
  },
  {
    manualTitle: "Bots genéricos que inventan respuestas",
    manualDesc: "Muchos chatbots improvisan precios o prometen cosas sin forma de probarlos antes.",
    saintDesc: "Banco de pruebas QA por versiones: pruebas tu agente antes de publicar y solo usa datos verificados.",
  },
  {
    manualTitle: "Herramientas sueltas y pagos confusos",
    manualDesc: "CRM aparte, agenda aparte, cotizaciones en Excel y comprobantes perdidos en el chat.",
    saintDesc: "Todo en un solo panel (CRM, embudos, agenda, cotizaciones y soporte) con pagos siempre verificados por ti.",
  },
  {
    manualTitle: "Sin visibilidad de por qué se pierden ventas",
    manualDesc: "No sabes cuántas oportunidades se enfrían ni qué preguntan tus clientes sin respuesta.",
    saintDesc: "Analíticas comerciales reales y auditor semanal inteligente con acciones directas para mejorar tu agente.",
  },
];

export const HOW_STEPS = [
  {
    num: "1",
    title: "Configura tu negocio",
    desc: "Datos, horario, métodos de pago y políticas de entrega. Te guiamos paso a paso.",
  },
  {
    num: "2",
    title: "Conecta tu WhatsApp",
    desc: "Usas tu propio número mediante el procedimiento oficial de WhatsApp Business. Te acompañamos en la conexión.",
  },
  {
    num: "3",
    title: "Personaliza tu agente",
    desc: "Carga productos y precios en dólares, y cuéntale a tu agente cómo quieres que atienda.",
  },
  {
    num: "4",
    title: "Automatiza y recibe pedidos",
    desc: "El agente atiende y arma cada pedido. Tú verificas el pago en el panel y lo despachas.",
  },
];

export const ORDER_FLOW_PILLS = [
  "Nuevo",
  "Pendiente de pago",
  "Pago por verificar",
  "Confirmado",
  "En preparación",
  "Listo",
  "Entregado",
];

export interface DemoOrder {
  id: string;
  customer: string;
  phone: string;
  time: string;
  status: "Pago por verificar" | "Confirmado" | "Completado" | "Cancelado";
  paymentMethod: string;
  verified: boolean;
  items: { name: string; qty: number; unit: string; subtotal: string }[];
  total: string;
}

export const INITIAL_DEMO_ORDERS: DemoOrder[] = [
  {
    id: "#0014",
    customer: "María P.",
    phone: "+584120000014",
    time: "8:14 p. m.",
    status: "Pago por verificar",
    paymentMethod: "Pago Móvil",
    verified: false,
    items: [
      { name: "Hamburguesa clásica", qty: 2, unit: "6,50 c/u", subtotal: "13,00" },
      { name: "Refresco 1 L", qty: 1, unit: "1,50 c/u", subtotal: "1,50" },
    ],
    total: "14,50",
  },
  {
    id: "#0013",
    customer: "José R.",
    phone: "+584140000013",
    time: "8:02 p. m.",
    status: "Confirmado",
    paymentMethod: "Pago Móvil",
    verified: true,
    items: [
      { name: "Pepito de pollo", qty: 1, unit: "7,00 c/u", subtotal: "7,00" },
      { name: "Tequeños (12 und.)", qty: 1, unit: "5,00 c/u", subtotal: "5,00" },
    ],
    total: "12,00",
  },
  {
    id: "#0012",
    customer: "Ana G.",
    phone: "+584240000012",
    time: "7:47 p. m.",
    status: "Pago por verificar",
    paymentMethod: "Transferencia",
    verified: false,
    items: [
      { name: "Hamburguesa clásica", qty: 1, unit: "6,50 c/u", subtotal: "6,50" },
      { name: "Refresco 1 L", qty: 2, unit: "1,50 c/u", subtotal: "3,00" },
    ],
    total: "9,50",
  },
  {
    id: "#0011",
    customer: "Luis M.",
    phone: "+584160000011",
    time: "7:20 p. m.",
    status: "Completado",
    paymentMethod: "Zelle",
    verified: true,
    items: [
      { name: "Tequeños (12 und.)", qty: 3, unit: "5,00 c/u", subtotal: "15,00" },
    ],
    total: "15,00",
  },
];

export interface UseCaseItem {
  id: string;
  label: string;
  icon: IconName;
  desc: string;
  bullets: string[];
  note?: string;
  q: string;
  a: string;
}

export const USE_CASES: UseCaseItem[] = [
  {
    id: "restaurantes",
    label: "Restaurantes y comida para llevar",
    icon: "utensils",
    desc: "Las noches de más pedidos son las de más mensajes. El agente toma cada pedido completo mientras la cocina trabaja.",
    bullets: [
      "Menú con precios en dólares",
      "Delivery o retiro con dirección",
      "Total en bolívares con la tasa del día",
    ],
    q: "¿Tienen tequeños? ¿Cuánto cuestan?",
    a: "Sí. Tequeños (12 und.): $5,00. ¿Quieres agregarlos a tu pedido?",
  },
  {
    id: "tiendas",
    label: "Tiendas y comercios",
    icon: "store",
    desc: "Disponibilidad, precios y formas de pago se responden al instante, y el cliente aparta su compra sin esperar.",
    bullets: [
      "Catálogo por categorías",
      "Productos disponibles o agotados",
      "Pedido con retiro en tienda o envío",
    ],
    q: "¿Tienen la franela negra en talla M?",
    a: "Sí, la tenemos en talla M por $12,00. ¿La apartamos para retiro o te la enviamos?",
  },
  {
    id: "servicios",
    label: "Negocios de servicios",
    icon: "briefcase",
    desc: "Precios, zonas de atención y requisitos se responden solos; tú recibes cada solicitud con los datos que necesitas.",
    bullets: [
      "Lista de servicios con precio de referencia",
      "Datos del cliente y dirección",
      "Aviso al equipo para coordinar",
    ],
    note: "La agenda de citas y reservas llegará en una próxima versión.",
    q: "¿Cuánto cuesta el mantenimiento de un aire acondicionado?",
    a: "El mantenimiento cuesta desde $25,00. Si me dejas tu zona y tu nombre, el equipo te contacta para coordinar.",
  },
  {
    id: "empresas",
    label: "Empresas que reciben consultas",
    icon: "building",
    desc: "Cuando la mayoría de mensajes son preguntas, el agente responde lo habitual y te deja solo los casos especiales.",
    bullets: [
      "Preguntas frecuentes con tus respuestas",
      "Horario y ubicación",
      "Paso a una persona cuando hace falta",
    ],
    q: "¿Están abiertos los sábados?",
    a: "Sí, los sábados atendemos de 9:00 a 14:00. ¿Te ayudo con algo más?",
  },
];

export interface PricingPlan {
  id: "base" | "pro";
  name: string;
  badge?: string;
  tagline: string;
  monthlyPrice: number;
  annualMonthlyPrice: number;
  annualTotal: number;
  annualSavings: number;
  channels: string[];
  features: string[];
  featured: boolean;
  ctaLabel: string;
}

export const PRICING_PLANS: PricingPlan[] = [
  {
    id: "base",
    name: "Plan Base",
    tagline: "Ideal para negocios que atienden y venden por WhatsApp e Instagram.",
    monthlyPrice: 35,
    annualMonthlyPrice: 28,
    annualTotal: 336,
    annualSavings: 84,
    channels: ["WhatsApp", "Instagram"],
    features: [
      "Canales incluidos: WhatsApp e Instagram",
      "Cupo mensual de tokens IA para operación diaria",
      "Atención automática 24/7 con tu catálogo y precios",
      "Gestión de pedidos y verificación de pagos en panel",
      "Acompañamiento inicial de configuración",
    ],
    featured: false,
    ctaLabel: "Elegir Plan Base",
  },
  {
    id: "pro",
    name: "Plan Pro",
    badge: "Más completo",
    tagline: "Para operaciones de mayor volumen con atención omnicanal completa.",
    monthlyPrice: 195,
    annualMonthlyPrice: 156,
    annualTotal: 1872,
    annualSavings: 468,
    channels: ["WhatsApp", "Instagram", "Facebook", "TikTok"],
    features: [
      "Canales incluidos: WhatsApp, Instagram, Facebook y TikTok",
      "Alta capacidad mensual de tokens IA para mayor volumen",
      "Todo lo incluido en el Plan Base",
      "Atención omnicanal centralizada en un solo panel",
      "Soporte prioritario y optimización continua del agente",
    ],
    featured: true,
    ctaLabel: "Elegir Plan Pro",
  },
];

export const FAQ_ITEMS = [
  {
    q: "¿Qué es Saint Agente IA?",
    a: "Es un agente con inteligencia artificial que se conecta a la cuenta de WhatsApp de tu negocio. Responde consultas con la información que tú cargas, guía a tus clientes en la compra y te entrega cada pedido ordenado en un panel.",
  },
  {
    q: "¿Ya está disponible?",
    a: "Saint Agente IA está en fase beta. Contáctanos y te ayudamos a configurarlo para tu negocio.",
  },
  {
    q: "¿Cuánto cuesta?",
    a: "Tenemos dos planes: Plan Base por $35/mes (WhatsApp e Instagram) y Plan Pro por $195/mes (WhatsApp, Instagram, Facebook y TikTok, con mayor capacidad de tokens IA). Con el plan anual ahorras 20%: $28/mes en Base ($336/año) y $156/mes en Pro ($1,872/año).",
  },
  {
    q: "¿Cómo funciona el agente?",
    a: "Usa inteligencia artificial para entender lo que escriben tus clientes, tal como se lo escribirían a una persona: sin menús numerados ni palabras clave. Responde de forma natural y solo con la información que tú autorizas.",
  },
  {
    q: "¿Qué necesito para comenzar?",
    a: "Un número de WhatsApp para tu negocio, acceso de administrador a esa cuenta y la información básica: productos, precios, horario y métodos de pago. Te acompañamos durante la configuración.",
  },
  {
    q: "¿Cómo cargo mi catálogo?",
    a: "Desde el panel agregas cada producto o servicio con su nombre, precio en dólares, categoría y disponibilidad. Puedes marcar un producto como agotado y el agente dejará de ofrecerlo.",
  },
  {
    q: "¿Cómo se gestionan los pedidos y los pagos?",
    a: "El agente arma el pedido, muestra el total en dólares y en bolívares y pide al cliente el comprobante. Una persona de tu equipo verifica el pago en el panel; solo entonces el pedido pasa a confirmado. Después lo avanzas a preparación, listo y entregado.",
  },
  {
    q: "¿Cómo se calcula el monto en bolívares?",
    a: "Con la tasa oficial del día, que se actualiza automáticamente. Si tu negocio trabaja con otra tasa, puedes escribirla a mano. Cada pedido guarda la tasa con la que se calculó.",
  },
  {
    q: "¿Cómo se conecta WhatsApp?",
    a: "Usas tu propio número y se conecta mediante el procedimiento oficial de WhatsApp Business. Tu número y tu marca siguen siendo tuyos.",
  },
  {
    q: "¿Qué pasa cuando el agente necesita ayuda humana?",
    a: "Si un cliente pide hablar con una persona, el agente se pausa en esa conversación y avisa a tu equipo. Tu equipo responde desde WhatsApp y, al terminar, devuelve la conversación al agente.",
  },
];
