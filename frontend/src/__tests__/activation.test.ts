import { recordActivation, startActivation } from "../landing/conversion";

test("solo mide hitos del negocio nuevo una vez y sin sus identificadores", () => {
  const events: unknown[] = [];
  const capture = (event: Event) => events.push((event as CustomEvent).detail);
  window.addEventListener("saint:conversion", capture);
  try {
    recordActivation("other", true, 3, true);
    startActivation("example");
    recordActivation("example", true, 0, false);
    recordActivation("example", true, 1, true);
    recordActivation("example", true, 2, true);
    expect(events).toEqual(["business_created", "first_channel", "first_reply", "paid_activation"].map(event => ({event})));
  } finally {
    window.removeEventListener("saint:conversion", capture);
    localStorage.removeItem("saint:activation:example");
  }
});
