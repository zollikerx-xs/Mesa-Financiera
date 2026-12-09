"""Revisa que todo esté listo, sin mostrar el valor de ninguna llave.

  python verificar_configuracion.py           → revisa llaves y el token de Telegram
  python verificar_configuracion.py --yahoo   → además prueba que Yahoo Finance responda (gratis, sin llave)
"""
import sys

from mesa import config


def main():
    print("🔎 Estado de la configuración")
    for nombre, estado in config.resumen().items():
        print(f"  {nombre:<22} {estado}")

    errores = 0
    if config.TELEGRAM_BOT_TOKEN:
        try:
            from mesa.telegram_io import verificar_bot
            print(f"  Telegram                ✅ bot @{verificar_bot()} responde")
        except Exception as error:
            errores += 1
            print(f"  Telegram                ❌ {error}")

    if "--yahoo" in sys.argv:
        if config.MODO_SIMULACION:
            print("  Yahoo Finance           ⬜ omitido: estás en modo simulación")
        else:
            from mesa.agentes import agente_recolector
            ficha, _ = agente_recolector("AAPL")
            if ficha["fuente"] == "Yahoo Finance":
                print(f"  Yahoo Finance           ✅ respondió (AAPL a {ficha['precio']} {ficha['moneda']})")
            else:
                errores += 1
                print(f"  Yahoo Finance           ❌ {ficha['fuente']}")

    if not config.ANTHROPIC_API_KEY and not config.MODO_SIMULACION:
        print("\nℹ️  Sin ANTHROPIC_API_KEY: los datos son reales, pero Euler y Vera trabajan sin IA.")
    if config.MODO_SIMULACION:
        print("\nℹ️  Estás en MODO SIMULACIÓN: todo funciona, pero con datos ficticios.")
    sys.exit(1 if errores else 0)


if __name__ == "__main__":
    main()
