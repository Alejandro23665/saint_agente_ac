"""Crear un enlace de registro de un negocio nuevo.

Uso:
    uv run python -m app.scripts.crear_enlace_registro
    uv run python -m app.scripts.crear_enlace_registro --plan pro --dias 60

Imprime el enlace para dárselo al cliente (`{PANEL_URL}/registro#<token>`). El enlace sirve
una sola vez y vence a los 30 días (o los que digas). La base guarda solo su huella.
"""

import argparse
import asyncio

from app.services import registration


async def main_async(plan: str | None, dias: int) -> None:
    info, link = await registration.create_link(plan=plan, expires_in_days=dias)
    print("Enlace de registro (se muestra una sola vez):")
    print(f"  {link}")
    print(f"Vence: {info.expires_at:%Y-%m-%d %H:%M} UTC")
    if info.plan:
        print(f"Plan: {info.plan}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--plan", default=None, help="plan con el que entra el cliente")
    parser.add_argument(
        "--dias", type=int, default=registration.LINK_DAYS, help="cuántos días dura el enlace"
    )
    args = parser.parse_args()
    asyncio.run(main_async(args.plan, args.dias))


if __name__ == "__main__":
    main()
