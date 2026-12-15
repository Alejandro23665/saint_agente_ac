/**
 * Motor conversacional de Saint (módulo aislado).
 *
 * Recopila progresivamente la información esencial del negocio una pregunta a la vez:
 *   1. Nombre comercial
 *   2. Sector o categoría
 *   3. Descripción del negocio
 *   4. Ubicación y dirección (con inferencia de país/zona horaria y geocodificación)
 *   5. Horarios de atención (presets rápidos o texto libre en español)
 *   6. Productos o servicios
 *   7. Información de contacto
 *   8. Canales digitales (WhatsApp / Instagram)
 *
 * Soporta respuestas compuestas (evita repetir preguntas), correcciones en cualquier
 * momento y confirmación explícita antes de guardar en el backend existente.
 */
import type { DayKey } from "../api/types";
import type { IconName } from "../components/Icon";

export type SaintField =
  | "businessName"
  | "sector"
  | "description"
  | "location"
  | "hours"
  | "products"
  | "contact"
  | "channels"
  | "confirm";

export interface SaintProfile {
  businessName: string;
  sector: string;
  description: string;
  descriptionSkipped: boolean;
  locationText: string;
  city: string;
  address: string;
  countryCode: string;
  timezone: string;
  hoursText: string;
  hoursDays: Record<DayKey, string[][]> | null;
  products: string;
  productsSkipped: boolean;
  contact: string;
  contactSkipped: boolean;
  channels: string;
}

export interface QuickOption {
  id: string;
  label: string;
  value: string;
  icon?: IconName;
}

export const INITIAL_PROFILE: SaintProfile = {
  businessName: "",
  sector: "",
  description: "",
  descriptionSkipped: false,
  locationText: "",
  city: "",
  address: "",
  countryCode: "VE",
  timezone: "America/Caracas",
  hoursText: "",
  hoursDays: null,
  products: "",
  productsSkipped: false,
  contact: "",
  contactSkipped: false,
  channels: "",
};

export const SECTOR_OPTIONS: QuickOption[] = [
  { id: "rest", label: "Restaurante", value: "Restaurantes y gastronomía", icon: "utensils" },
  { id: "shop", label: "Tienda o comercio", value: "Tiendas y comercios", icon: "store" },
  { id: "serv", label: "Servicios profesionales", value: "Servicios profesionales", icon: "briefcase" },
  { id: "beauty", label: "Belleza y estética", value: "Belleza y estética", icon: "scissors" },
  { id: "health", label: "Salud y bienestar", value: "Salud y bienestar", icon: "heartPulse" },
  { id: "other", label: "Otro negocio", value: "Empresas y otros negocios", icon: "more" },
];

export const HOURS_OPTIONS: QuickOption[] = [
  { id: "h-week", label: "Lun a Vie · 9:00 a 18:00", value: "Lunes a Viernes de 9:00 a 18:00", icon: "clock" },
  { id: "h-sat", label: "Lun a Sáb · 8:00 a 19:00", value: "Lunes a Sábado de 8:00 a 19:00", icon: "clock" },
  { id: "h-all", label: "Todos los días · 9:00 a 21:00", value: "Todos los días de 9:00 a 21:00", icon: "clock" },
  { id: "h-24", label: "Atención 24/7", value: "Todos los días 24 horas", icon: "clock" },
];

export const CHANNEL_OPTIONS: QuickOption[] = [
  { id: "ch-wa", label: "WhatsApp", value: "WhatsApp", icon: "phone" },
  { id: "ch-ig", label: "Instagram*", value: "Instagram", icon: "instagram" },
  { id: "ch-both", label: "WhatsApp e Instagram*", value: "WhatsApp e Instagram", icon: "sparkles" },
  { id: "ch-later", label: "Lo configuro después", value: "Por definir más adelante", icon: "clock" },
];

export const CONFIRM_OPTIONS: QuickOption[] = [
  { id: "ok", label: "Sí, guardar y continuar", value: "__CONFIRM__", icon: "check" },
  { id: "fix-name", label: "Corregir nombre", value: "__EDIT_NAME__", icon: "edit" },
  { id: "fix-loc", label: "Corregir ubicación", value: "__EDIT_LOCATION__", icon: "mapPin" },
  { id: "fix-hours", label: "Corregir horario", value: "__EDIT_HOURS__", icon: "clock" },
];

const SECTOR_KEYWORDS: { keywords: string[]; canonical: string }[] = [
  {
    keywords: [
      "restaurante",
      "comida",
      "café",
      "cafe",
      "cafetería",
      "panadería",
      "panaderia",
      "pizzería",
      "pizzeria",
      "hamburgues",
      "bar",
      "gastronom",
      "reposter",
      "dulce",
      "sushi",
      "delivery de comida",
    ],
    canonical: "Restaurantes y gastronomía",
  },
  {
    keywords: [
      "tienda",
      "comercio",
      "ropa",
      "zapato",
      "calzado",
      "ecommerce",
      "bodega",
      "supermercado",
      "ferretería",
      "ferreteria",
      "tecnología",
      "celulares",
      "accesorios",
      "boutique",
      "venta de",
    ],
    canonical: "Tiendas y comercios",
  },
  {
    keywords: [
      "servicio",
      "agencia",
      "consultor",
      "abogado",
      "contador",
      "contabilidad",
      "marketing",
      "diseño",
      "arquitect",
      "inmobiliaria",
      "taller",
      "mecánic",
      "software",
      "seguros",
    ],
    canonical: "Servicios profesionales",
  },
  {
    keywords: [
      "belleza",
      "estética",
      "estetica",
      "peluquer",
      "barber",
      "salón",
      "salon",
      "spa",
      "uñas",
      "unas",
      "cejas",
      "maquillaje",
      "cosmétic",
    ],
    canonical: "Belleza y estética",
  },
  {
    keywords: [
      "salud",
      "clínica",
      "clinica",
      "médic",
      "medic",
      "odontolog",
      "dentista",
      "psicólog",
      "psicolog",
      "farmacia",
      "gimnasio",
      "gym",
      "fitness",
      "nutric",
      "bienestar",
      "laboratorio",
    ],
    canonical: "Salud y bienestar",
  },
];

const CITY_GEO: {
  pattern: RegExp;
  city: string;
  countryCode: string;
  timezone: string;
  lat: number;
  lng: number;
}[] = [
  { pattern: /\b(caracas|chacao|baruta|hatillo|altamira|las mercedes)\b/i, city: "Caracas", countryCode: "VE", timezone: "America/Caracas", lat: 10.4806, lng: -66.9036 },
  { pattern: /\b(valencia|naguanagua)\b/i, city: "Valencia", countryCode: "VE", timezone: "America/Caracas", lat: 10.162, lng: -68.0077 },
  { pattern: /\b(maracaibo)\b/i, city: "Maracaibo", countryCode: "VE", timezone: "America/Caracas", lat: 10.6545, lng: -71.6406 },
  { pattern: /\b(barquisimeto)\b/i, city: "Barquisimeto", countryCode: "VE", timezone: "America/Caracas", lat: 10.0678, lng: -69.3474 },
  { pattern: /\b(maracay)\b/i, city: "Maracay", countryCode: "VE", timezone: "America/Caracas", lat: 10.2469, lng: -67.5958 },
  { pattern: /\b(lecher[ií]a|barcelona|puerto la cruz)\b/i, city: "Lechería", countryCode: "VE", timezone: "America/Caracas", lat: 10.193, lng: -64.696 },
  { pattern: /\b(margarita|porlamar)\b/i, city: "Porlamar", countryCode: "VE", timezone: "America/Caracas", lat: 10.9577, lng: -63.8491 },
  { pattern: /\b(m[eé]rida)\b/i, city: "Mérida", countryCode: "VE", timezone: "America/Caracas", lat: 8.5897, lng: -71.1561 },
  { pattern: /\b(bogot[aá])\b/i, city: "Bogotá", countryCode: "CO", timezone: "America/Bogota", lat: 4.711, lng: -74.0721 },
  { pattern: /\b(medell[ií]n)\b/i, city: "Medellín", countryCode: "CO", timezone: "America/Bogota", lat: 6.2442, lng: -75.5812 },
  { pattern: /\b(cali)\b/i, city: "Cali", countryCode: "CO", timezone: "America/Bogota", lat: 3.4516, lng: -76.532 },
  { pattern: /\b(barranquilla)\b/i, city: "Barranquilla", countryCode: "CO", timezone: "America/Bogota", lat: 10.9685, lng: -74.7813 },
  { pattern: /\b(ciudad de m[eé]xico|cdmx|m[eé]xico df)\b/i, city: "Ciudad de México", countryCode: "MX", timezone: "America/Mexico_City", lat: 19.4326, lng: -99.1332 },
  { pattern: /\b(monterrey)\b/i, city: "Monterrey", countryCode: "MX", timezone: "America/Mexico_City", lat: 25.6866, lng: -100.3161 },
  { pattern: /\b(guadalajara)\b/i, city: "Guadalajara", countryCode: "MX", timezone: "America/Mexico_City", lat: 20.6597, lng: -103.3496 },
  { pattern: /\b(buenos aires|caba)\b/i, city: "Buenos Aires", countryCode: "AR", timezone: "America/Argentina/Buenos_Aires", lat: -34.6037, lng: -58.3816 },
  { pattern: /\b(santiago)\b/i, city: "Santiago", countryCode: "CL", timezone: "America/Santiago", lat: -33.4489, lng: -70.6693 },
  { pattern: /\b(lima)\b/i, city: "Lima", countryCode: "PE", timezone: "America/Lima", lat: -12.0464, lng: -77.0428 },
  { pattern: /\b(quito)\b/i, city: "Quito", countryCode: "EC", timezone: "America/Guayaquil", lat: -0.1807, lng: -78.4678 },
  { pattern: /\b(guayaquil)\b/i, city: "Guayaquil", countryCode: "EC", timezone: "America/Guayaquil", lat: -2.171, lng: -79.9224 },
  { pattern: /\b(panam[aá])\b/i, city: "Panamá", countryCode: "PA", timezone: "America/Panama", lat: 8.9824, lng: -79.5199 },
  { pattern: /\b(santo domingo)\b/i, city: "Santo Domingo", countryCode: "DO", timezone: "America/Santo_Domingo", lat: 18.4861, lng: -69.9312 },
  { pattern: /\b(madrid)\b/i, city: "Madrid", countryCode: "ES", timezone: "Europe/Madrid", lat: 40.4168, lng: -3.7038 },
  { pattern: /\b(barcelona)\b/i, city: "Barcelona", countryCode: "ES", timezone: "Europe/Madrid", lat: 41.3874, lng: 2.1686 },
  { pattern: /\b(miami|orlando|nueva york|new york)\b/i, city: "Miami", countryCode: "US", timezone: "America/New_York", lat: 25.7617, lng: -80.1918 },
];

export function detectSector(text: string): string | null {
  const lower = text.toLowerCase();
  for (const item of SECTOR_OPTIONS) {
    if (lower === item.label.toLowerCase() || lower === item.value.toLowerCase()) {
      return item.value;
    }
  }
  for (const group of SECTOR_KEYWORDS) {
    if (group.keywords.some((k) => lower.includes(k))) {
      return group.canonical;
    }
  }
  return null;
}

export function detectCity(text: string) {
  for (const item of CITY_GEO) {
    if (item.pattern.test(text)) return item;
  }
  return null;
}

function to24h(hour: number, minute: number, meridiem?: string): string {
  let h = hour;
  if (meridiem) {
    const m = meridiem.toLowerCase();
    if (m === "pm" && h < 12) h += 12;
    if (m === "am" && h === 12) h = 0;
  }
  h = Math.min(Math.max(h, 0), 23);
  const mm = Math.min(Math.max(minute, 0), 59);
  return `${String(h).padStart(2, "0")}:${String(mm).padStart(2, "0")}`;
}

export function parseHoursFromText(text: string): Record<DayKey, string[][]> {
  const lower = text.toLowerCase();

  if (lower.includes("24/7") || lower.includes("24 horas") || lower.includes("siempre")) {
    return {
      mon: [["00:00", "23:59"]],
      tue: [["00:00", "23:59"]],
      wed: [["00:00", "23:59"]],
      thu: [["00:00", "23:59"]],
      fri: [["00:00", "23:59"]],
      sat: [["00:00", "23:59"]],
      sun: [["00:00", "23:59"]],
    };
  }

  // Detectar franja horaria (ej. "8am a 5pm", "9:00 a 18:00", "10 a 20")
  const timeMatch =
    /(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\s*(?:a|hasta|-|–)\s*(\d{1,2})(?::(\d{2}))?\s*(am|pm)?/i.exec(
      text,
    );
  let start = "09:00";
  let end = "18:00";
  if (timeMatch) {
    const h1 = Number(timeMatch[1]);
    const m1 = Number(timeMatch[2] || 0);
    const mer1 = timeMatch[3];
    let h2 = Number(timeMatch[4]);
    const m2 = Number(timeMatch[5] || 0);
    const mer2 = timeMatch[6];
    start = to24h(h1, m1, mer1);
    if (!mer2 && h2 <= h1 && h2 <= 11) h2 += 12;
    end = to24h(h2, m2, mer2);
    if (end <= start) end = "18:00";
  }

  const range: string[][] = [[start, end]];
  const allDays = lower.includes("todos") || lower.includes("domingo") || lower.includes("lunes a domingo");
  const includesSat = allDays || lower.includes("sábado") || lower.includes("sabado") || lower.includes("sáb") || lower.includes("sab");

  return {
    mon: range,
    tue: range,
    wed: range,
    thu: range,
    fri: range,
    sat: includesSat ? range : [],
    sun: allDays ? range : [],
  };
}

export function isSkipIntent(text: string): boolean {
  const lower = text.trim().toLowerCase();
  return /^(omitir|saltar|ninguno|ninguna|despu[eé]s|luego|paso|no tengo|no por ahora|ahora no)$/i.test(
    lower,
  );
}

export function detectCorrectionField(text: string): SaintField | null {
  const lower = text.toLowerCase();
  const wantsEdit = /\b(correg|cambi|editar|modific|arregl|equivoc)\w*/i.test(lower);
  if (!wantsEdit && !lower.startsWith("__edit_")) return null;
  if (lower.includes("__edit_name__") || lower.includes("nombre")) return "businessName";
  if (lower.includes("sector") || lower.includes("categor")) return "sector";
  if (lower.includes("descrip")) return "description";
  if (lower.includes("__edit_location__") || lower.includes("ubicac") || lower.includes("direcc") || lower.includes("ciudad")) {
    return "location";
  }
  if (lower.includes("__edit_hours__") || lower.includes("horar") || lower.includes("hora")) return "hours";
  if (lower.includes("contact") || lower.includes("tel[eé]fono") || lower.includes("correo")) return "contact";
  if (lower.includes("canal") || lower.includes("whatsapp") || lower.includes("instagram")) return "channels";
  return null;
}

export function nextMissingField(profile: SaintProfile): SaintField {
  if (!profile.businessName) return "businessName";
  if (!profile.sector) return "sector";
  if (!profile.description && !profile.descriptionSkipped) return "description";
  if (!profile.locationText) return "location";
  if (!profile.hoursText) return "hours";
  if (!profile.contact && !profile.contactSkipped) return "contact";
  if (!profile.channels) return "channels";
  return "confirm";
}

export function questionFor(field: SaintField, profile: SaintProfile): {
  text: string;
  options?: QuickOption[];
} {
  const name = profile.businessName || "tu negocio";
  switch (field) {
    case "businessName":
      return { text: "¿Cómo se llama tu negocio?" };
    case "sector":
      return {
        text: `¡Excelente! ¿A qué se dedica ${name}?\nSelecciona una opción o escríbeme libremente.`,
        options: SECTOR_OPTIONS,
      };
    case "description":
      return {
        text: `Cuéntame en una o dos frases qué hace especial a ${name}. Así tu agente podrá presentarse mejor con tus clientes.`,
        options: [{ id: "skip-desc", label: "Omitir por ahora", value: "Omitir" }],
      };
    case "location":
      return {
        text: `¿En qué ciudad y dirección atiende ${name}? (Por ejemplo: "Caracas, Chacao" o "Solo tienda online en Bogotá").`,
      };
    case "hours":
      return {
        text: `¿Cuál es el horario de atención de ${name}? Puedes elegir una opción o escribirlo con tus palabras.`,
        options: HOURS_OPTIONS,
      };
    case "products":
      return {
        text: `¿Cuáles son los principales productos o servicios que ofrece ${name}? Esto se guardará para que tu agente pueda responder preguntas frecuentes.`,
        options: [{ id: "skip-prod", label: "Lo agrego luego", value: "Omitir" }],
      };
    case "contact":
      return {
        text: "¿Qué número de teléfono, correo o sitio web quieres que tu agente comparta cuando un cliente pida contacto?",
        options: [{ id: "skip-contact", label: "Omitir por ahora", value: "Omitir" }],
      };
    case "channels":
      return {
        text:
          "¿Por qué canales digitales quieres atender con tu agente de IA?\n\n* El acceso a Instagram es únicamente asistido por nuestro equipo (a diferencia de WhatsApp, que puedes conectar directamente con un código QR).",
        options: CHANNEL_OPTIONS,
      };
    case "confirm": {
      const lines = [
        `¡Perfecto! Esto es lo que tengo listo para **${profile.businessName}**:`,
        `• Sector: ${profile.sector}`,
        profile.description ? `• Descripción: ${profile.description}` : null,
        `• Ubicación: ${profile.locationText} (${profile.timezone})`,
        `• Horario: ${profile.hoursText}`,
        profile.products ? `• Productos / servicios: ${profile.products}` : null,
        profile.contact ? `• Contacto: ${profile.contact}` : null,
        `• Canales: ${profile.channels}`,
        `\n¿Confirmamos y guardamos esta configuración? Si deseas cambiar algo, solo dímelo.`,
      ].filter(Boolean);
      return {
        text: lines.join("\n"),
        options: CONFIRM_OPTIONS,
      };
    }
  }
}

export function cleanBusinessName(raw: string): string {
  return raw
    .replace(/^(hola[,!.\s]*|mi negocio se llama\s+|se llama\s+|somos\s+|nos llamamos\s+|el nombre es\s+)/i, "")
    .split(/[,.;]\s*(?:es un|es una|somos|ubicado|en\s+)/i)[0]
    .trim()
    .slice(0, 120);
}

export async function geocodeLocation(profile: SaintProfile): Promise<{
  lat: number;
  lng: number;
  city: string;
  countryCode: string;
  timezone: string;
}> {
  const known = detectCity(profile.locationText);
  try {
    const query = new URLSearchParams({
      format: "jsonv2",
      q: profile.locationText,
      limit: "1",
      addressdetails: "1",
    });
    const res = await fetch(`https://nominatim.openstreetmap.org/search?${query}`, {
      headers: { Accept: "application/json" },
    });
    if (res.ok) {
      const items = (await res.json()) as {
        lat: string;
        lon: string;
        address?: { city?: string; town?: string; state?: string; country_code?: string };
      }[];
      if (items[0]) {
        const lat = Number(items[0].lat);
        const lng = Number(items[0].lon);
        const addr = items[0].address ?? {};
        const cc = (addr.country_code || known?.countryCode || profile.countryCode || "VE").toUpperCase();
        if (Number.isFinite(lat) && Number.isFinite(lng)) {
          return {
            lat,
            lng,
            city: addr.city || addr.town || known?.city || profile.city || profile.locationText.slice(0, 60),
            countryCode: cc,
            timezone: known?.timezone || profile.timezone || "America/Caracas",
          };
        }
      }
    }
  } catch {
    // Si no hay conexión a Nominatim, usamos coordenadas de referencia seguras.
  }
  return {
    lat: known?.lat ?? 10.4806,
    lng: known?.lng ?? -66.9036,
    city: known?.city || profile.city || profile.locationText.slice(0, 60),
    countryCode: known?.countryCode || profile.countryCode || "VE",
    timezone: known?.timezone || profile.timezone || "America/Caracas",
  };
}
