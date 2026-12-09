"""Comunicación con Telegram mediante la Bot API (solo peticiones HTTP, sin librerías extra)."""
import json

import requests

from . import config

LIMITE_MENSAJE = 4000          # Telegram acepta hasta 4096 caracteres por mensaje


def _url(metodo):
    if not config.TELEGRAM_BOT_TOKEN:
        raise RuntimeError("Falta TELEGRAM_BOT_TOKEN (créalo con @BotFather).")
    return f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}/{metodo}"


# Menú azul de Telegram (botón "Menú" junto al cuadro de texto): comando → descripción
COMANDOS_MENU = [
    ("analiza", "Analiza una acción. Ejemplo: /analiza AAPL"),
    ("menu", "Muestra los botones con acciones populares"),
    ("ayuda", "Explica cómo funciona la Mesa Financiera"),
]

# Botones rápidos que aparecen debajo del chat (cada uno envía el texto tal cual)
BOTONES_RAPIDOS = [
    ["/analiza AAPL", "/analiza MSFT"],
    ["/analiza NVDA", "/analiza WALMEX.MX"],
    ["/ayuda"],
]


def _revisar(respuesta, que):
    datos = respuesta.json()
    if not datos.get("ok"):
        raise RuntimeError(f"Telegram rechazó {que}: {datos.get('description')}")
    return datos


def enviar(chat_id, texto):
    respuesta = requests.post(_url("sendMessage"),
                              data={"chat_id": chat_id, "text": texto[:LIMITE_MENSAJE]}, timeout=20)
    return _revisar(respuesta, "el mensaje")


def enviar_con_botones(chat_id, texto, botones=BOTONES_RAPIDOS):
    """Envía un mensaje con un teclado de botones rápidos debajo del chat."""
    teclado = {"keyboard": [[{"text": b} for b in fila] for fila in botones],
               "resize_keyboard": True, "is_persistent": True,
               "input_field_placeholder": "/analiza TICKER"}
    respuesta = requests.post(_url("sendMessage"), timeout=20, data={
        "chat_id": chat_id, "text": texto[:LIMITE_MENSAJE], "reply_markup": json.dumps(teclado)})
    return _revisar(respuesta, "el menú")


def enviar_documento(chat_id, ruta, leyenda=""):
    """Envía un archivo (por ejemplo el reporte PDF) al chat."""
    with open(ruta, "rb") as archivo:
        respuesta = requests.post(_url("sendDocument"), timeout=60,
                                  data={"chat_id": chat_id, "caption": leyenda[:1000]},
                                  files={"document": (ruta.replace("\\", "/").split("/")[-1], archivo,
                                                      "application/pdf")})
    return _revisar(respuesta, "el documento")


def configurar_menu():
    """Registra los comandos en el botón "Menú" de Telegram. Es seguro repetirlo."""
    comandos = [{"command": c, "description": d} for c, d in COMANDOS_MENU]
    _revisar(requests.post(_url("setMyCommands"), timeout=20,
                           data={"commands": json.dumps(comandos, ensure_ascii=False)}), "el menú de comandos")
    _revisar(requests.post(_url("setChatMenuButton"), timeout=20,
                           data={"menu_button": json.dumps({"type": "commands"})}), "el botón de menú")


def verificar_bot():
    """Devuelve el @usuario del bot o lanza un error claro si el token es inválido."""
    datos = requests.get(_url("getMe"), timeout=20).json()
    if not datos.get("ok"):
        raise RuntimeError("Token de Telegram inválido. Revísalo con @BotFather.")
    return datos["result"]["username"]


def preparar_polling():
    """Quita un webhook previo; si existe, getUpdates no funciona."""
    requests.get(_url("deleteWebhook"), timeout=20)


def obtener_mensajes(offset=None, espera=0):
    """Mensajes pendientes. Telegram los guarda hasta 24 h si nadie los lee."""
    parametros = {"timeout": espera}
    if offset is not None:
        parametros["offset"] = offset
    datos = requests.get(_url("getUpdates"), params=parametros, timeout=espera + 15).json()
    if not datos.get("ok"):
        raise RuntimeError(f"getUpdates falló: {datos.get('description')}")
    return datos["result"]


def confirmar_leidos(ultimo_update_id):
    """Marca como leídos todos los mensajes hasta ese id, para no procesarlos dos veces."""
    obtener_mensajes(offset=ultimo_update_id + 1)


def chat_autorizado(chat_id):
    """Si TELEGRAM_CHAT_ID está configurado, solo ese chat puede usar el bot."""
    return not config.TELEGRAM_CHAT_ID or str(chat_id) == config.TELEGRAM_CHAT_ID
