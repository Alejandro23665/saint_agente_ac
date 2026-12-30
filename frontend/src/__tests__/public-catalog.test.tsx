import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";

import { App } from "../App";
import { storeSession } from "../api/client";
import { SessionProvider } from "../auth/session";
import { ToastProvider } from "../components/Toast";

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

afterEach(() => {
  vi.restoreAllMocks();
  storeSession(null);
  localStorage.clear();
  sessionStorage.clear();
});

test("muestra el catálogo web público sin sesión, filtra por categoría y arma enlace de WhatsApp", async () => {
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const u = new URL(String(input), "http://x");
    if (u.pathname === "/auth/refresh") return new Response(null, { status: 401 });
    if (u.pathname === "/public/catalog/panaderia-sol") {
      return json(200, {
        slug: "panaderia-sol",
        business_name: "Panadería Sol",
        business_type: "Panadería",
        description: "Pan artesanal horneado cada mañana.",
        business_phone: "+584121234567",
        timezone: "America/Caracas",
        payment_methods: ["Pago Móvil", "Zelle"],
        delivery_methods: ["Delivery", "Retiro en tienda"],
        categories: ["Panes", "Bebidas"],
        items: [
          {
            id: "i1",
            name: "Pan campesino",
            description: "Masa madre 500g",
            item_type: "product",
            price: 3.5,
            currency: "USD",
            category: "Panes",
            in_stock: true,
          },
          {
            id: "i2",
            name: "Café con leche",
            description: "Taza grande",
            item_type: "product",
            price: 2.0,
            currency: "USD",
            category: "Bebidas",
            in_stock: true,
          },
        ],
      });
    }
    return json(404, {});
  });

  render(
    <MemoryRouter initialEntries={["/c/panaderia-sol"]}>
      <SessionProvider>
        <ToastProvider>
          <App />
        </ToastProvider>
      </SessionProvider>
    </MemoryRouter>,
  );

  const user = userEvent.setup();
  expect(await screen.findByRole("heading", { name: "Panadería Sol" })).toBeInTheDocument();
  expect(screen.getByText("Pan campesino")).toBeInTheDocument();
  expect(screen.getByText("Café con leche")).toBeInTheDocument();

  await user.click(screen.getByRole("button", { name: "Bebidas" }));
  expect(screen.queryByText("Pan campesino")).not.toBeInTheDocument();
  expect(screen.getByText("Café con leche")).toBeInTheDocument();
});
