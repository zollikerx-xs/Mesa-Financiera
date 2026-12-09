"""Interpreta los mensajes que el alumno escribe en Telegram (lo comparten el bot continuo y GitHub Actions)."""
from .pipeline import normalizar_ticker, pipeline
from .telegram_io import chat_autorizado, enviar, enviar_con_botones, enviar_documento

AYUDA = ("🤖 Mesa Financiera de 3 agentes\n"
         "/analiza TICKER → ejemplo: /analiza AAPL (México: /analiza WALMEX.MX)\n"
         "/menu → botones con acciones populares\n"
         "/ayuda → este mensaje\n\n"
         "Batuta dirige: Iris (datos de Yahoo Finance) → Euler (análisis) → Vera (nota).\n"
         "Con cada análisis recibes también un reporte en PDF.")

MENU = "📋 Menú de la Mesa Financiera\nElige una acción con los botones o escribe /analiza TICKER."


def es_analisis(texto):
    return _comando(texto) == "/analiza"


def _comando(texto):
    """'/analiza@MiBot AAPL' → '/analiza'."""
    primera = (texto or "").strip().split(maxsplit=1)[0] if (texto or "").strip() else ""
    return primera.split("@")[0].lower()


def atender(mensaje):
    """Procesa un mensaje de Telegram. Devuelve el resultado del pipeline o None."""
    chat_id = mensaje["chat"]["id"]
    texto = (mensaje.get("text") or "").strip()

    if not chat_autorizado(chat_id):
        enviar(chat_id, "Este bot es privado.")
        return None
    comando = _comando(texto)
    if comando in ("/start", "/menu"):
        enviar_con_botones(chat_id, MENU)
        return None
    if comando != "/analiza":
        enviar_con_botones(chat_id, AYUDA)
        return None

    partes = texto.split()
    try:
        ticker = normalizar_ticker(partes[1] if len(partes) > 1 else "")
    except ValueError:
        enviar(chat_id, "Escribe un ticker válido. Ejemplo: /analiza MSFT")
        return None

    try:
        resultado = pipeline(ticker, avisar=lambda t: enviar(chat_id, t))
        enviar(chat_id, resultado["entrega_3_nota"])
    except Exception as error:
        enviar(chat_id, f"⚠️ No pude completar el análisis ({type(error).__name__}). "
                        "Intenta en unos minutos.")
        raise
    if resultado.get("pdf"):
        try:
            enviar_documento(chat_id, resultado["pdf"], f"📄 Reporte de {ticker} · Mesa Financiera")
        except Exception as error:                   # sin PDF, la nota ya llegó
            enviar(chat_id, f"⚠️ No pude enviar el PDF ({type(error).__name__}).")
    return resultado
