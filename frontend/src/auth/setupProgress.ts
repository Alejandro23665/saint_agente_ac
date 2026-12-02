// Recuerda que el usuario está a mitad del asistente de configuración, para que el
// panel no lo reemplace en cuanto se crea el negocio (paso 1) y para retomar si recarga.
const KEY = "saint.setup";

interface Progress {
  user: string;
  step: number;
}

function read(): Progress | null {
  try {
    const raw = window.localStorage.getItem(KEY);
    return raw ? (JSON.parse(raw) as Progress) : null;
  } catch {
    return null;
  }
}

export function startSetup(userId: string) {
  try {
    window.localStorage.setItem(KEY, JSON.stringify({ user: userId, step: 0 }));
  } catch {
    /* sin almacenamiento: el asistente sigue funcionando en esta pestaña */
  }
}

export function saveSetupStep(userId: string, step: number) {
  try {
    window.localStorage.setItem(KEY, JSON.stringify({ user: userId, step }));
  } catch {
    /* igual que arriba */
  }
}

export function setupStep(userId: string): number | null {
  const progress = read();
  return progress && progress.user === userId ? progress.step : null;
}

export function inSetup(userId: string): boolean {
  return setupStep(userId) !== null;
}

export function endSetup() {
  try {
    window.localStorage.removeItem(KEY);
  } catch {
    /* nada que limpiar */
  }
}
