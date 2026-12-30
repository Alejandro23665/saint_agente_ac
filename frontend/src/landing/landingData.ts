export interface DemoOrder {
  id: string;
  customer: string;
  time: string;
  status: "Pago por verificar" | "Confirmado" | "Completado" | "Cancelado";
  paymentMethod: string;
  items: { name: string; qty: number; subtotal: string }[];
  total: string;
}

export const DEMO_BUSINESS = {
  id: "comida",
  business: "Sabor de Casa",
  order: {
    id: "#0014",
    items: [
      { name: "Hamburguesa clásica", qty: 2, subtotal: "13,00" },
      { name: "Refresco 1 L", qty: 1, subtotal: "1,50" },
    ],
    total: "14,50",
  },
};

export function demoOrders(): DemoOrder[] {
  const { items, total } = DEMO_BUSINESS.order;
  return [
    { ...DEMO_BUSINESS.order, customer: "María P.", time: "8:14 p. m.", paymentMethod: "Pago Móvil", status: "Pago por verificar" },
    { id: "#0013", customer: "José R.", time: "8:02 p. m.", paymentMethod: "Pago Móvil", status: "Confirmado", items: [items[0]], total: items[0].subtotal },
    { id: "#0012", customer: "Ana G.", time: "7:47 p. m.", paymentMethod: "Transferencia", status: "Pago por verificar", items: [items[1]], total: items[1].subtotal },
    { id: "#0011", customer: "Luis M.", time: "7:20 p. m.", paymentMethod: "Zelle", status: "Completado", items, total },
  ];
}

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
}

export const PRICING_PLANS: PricingPlan[] = [
  {
    id: "base",
    name: "Plan Base",
    tagline: "Para empezar a tomar pedidos por chat.",
    monthlyPrice: 35,
    annualMonthlyPrice: 28,
    annualTotal: 336,
    annualSavings: 84,
    channels: ["WhatsApp", "Instagram"],
    features: [
      "Cupo mensual de IA para la atención diaria",
      "Atención automática 24/7 con tu catálogo y precios",
      "Gestión de pedidos y verificación de pagos en panel",
      "Acompañamiento inicial de configuración",
    ],
    featured: false,
  },
  {
    id: "pro",
    name: "Plan Pro",
    badge: "Más completo",
    tagline: "Para equipos con más canales y conversaciones.",
    monthlyPrice: 195,
    annualMonthlyPrice: 156,
    annualTotal: 1872,
    annualSavings: 468,
    channels: ["WhatsApp", "Instagram", "Facebook", "TikTok"],
    features: [
      "Mayor capacidad mensual de IA",
      "Todo lo incluido en el Plan Base",
      "Todos tus canales en un mismo panel",
      "Soporte prioritario y optimización continua del agente",
    ],
    featured: true,
  },
];

export const FAQ_ITEMS = [
  ["¿Qué necesito para empezar?", "Crea tu cuenta con tu correo y configura los datos del negocio. Para atender a clientes, conecta tu número de WhatsApp o tu cuenta profesional de Instagram y añade tus productos y precios."],
  ["¿Qué ocurre cuando termina la prueba?", "Al vencer el plazo o agotar las respuestas incluidas, el agente pausa las respuestas automáticas. Para continuar, elige un plan y solicita la activación por WhatsApp."],
  ["¿Puedo usar mi número de WhatsApp?", "Sí. En el panel puedes vincular el número de tu negocio y comprobar su estado. Si necesitas ayuda, te acompañamos en la conexión."],
  ["¿Puedo responder personalmente?", "Sí. Puedes pausar al agente en un chat, atender al cliente y devolverle la conversación al agente cuando termines."],
  ["¿Cómo sabe Saint qué productos ofrecer?", "Agrega los productos, precios y disponibilidad al catálogo. También puedes indicar horarios, métodos de pago, políticas de entrega y cómo quieres que responda."],
  ["¿Quién confirma el pago?", "Tu equipo revisa el comprobante y verifica que el dinero haya llegado. El agente recopila los datos del pedido y la decisión de confirmar el pago queda en tus manos."],
  ["¿Está disponible para mi negocio?", "Saint está en fase beta. Puedes iniciar la prueba o consultar con el equipo qué canales y funciones están disponibles para tu negocio."],
];
