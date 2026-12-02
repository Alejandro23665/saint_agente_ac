// Registro: primero la cuenta (usuario) y luego el negocio con los pasos.
import { api } from "./client";
import type {
  AccountIn,
  BusinessCommercialIn,
  BusinessIn,
  BusinessLocationIn,
  RegistrationPreview,
  Session,
} from "./types";

export const registrationApi = {
  preview: (token: string) =>
    api<RegistrationPreview>("/auth/registration/preview", {
      method: "POST",
      body: { token },
      auth: false,
    }),
  // Crea la cuenta (sin negocio) y deja la sesión abierta (usar desde useAuth().createAccount).
  createAccount: (body: AccountIn) =>
    api<Session>("/auth/registration/account", { method: "POST", body, auth: false }),
  // Crea el primer negocio del usuario (usar desde useAuth().createBusiness).
  createBusiness: (body: BusinessIn) =>
    api<Session>("/registration/business", { method: "POST", body }),
  saveLocation: (body: BusinessLocationIn) =>
    api<void>("/registration/business/location", { method: "PUT", body }),
  saveCommercial: (body: BusinessCommercialIn) =>
    api<void>("/registration/business/commercial", { method: "PUT", body }),
};
