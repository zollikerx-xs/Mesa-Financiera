"""Los tres agentes de la Mesa Financiera.

  Iris  · La Recolectora  (Agente 1) → consulta Yahoo Finance y entrega una FICHA (JSON)
  Euler · El Analista     (Agente 2) → recibe la ficha, Python calcula y Claude interpreta → ANÁLISIS (JSON)
  Vera  · La Comunicadora (Agente 3) → recibe el análisis y redacta la NOTA final para Telegram
  (Batuta, el orquestador que los dirige, vive en mesa/pipeline.py)

Regla de oro: los números los calcula el código; la IA solo interpreta.
"""
import json
from datetime import datetime, timezone

from . import config

DESCARGO = "Nota educativa, no es recomendación de inversión."
FIRMA_VERA = "✍️ Vera · Comunicadora"

# ----------------------------------------------------------------------
# Conexión con Claude (solo se usa fuera del modo simulación)
# ----------------------------------------------------------------------
_cliente = None


def _cliente_claude():
    global _cliente
    if _cliente is None:
        import anthropic
        _cliente = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
    return _cliente


def llamar_claude(system, mensaje, max_tokens=16000):
    """Envía un mensaje a Claude y devuelve el texto de la respuesta.

    Los modelos actuales "piensan" antes de responder y ese pensamiento cuenta
    dentro de max_tokens: con un límite chico se quedan sin espacio y la
    respuesta llega vacía. Por eso el límite es amplio y el esfuerzo es bajo
    (tarea sencilla = poco pensamiento = barato y rápido).
    """
    if not config.ANTHROPIC_API_KEY:
        raise RuntimeError("Falta ANTHROPIC_API_KEY")
    respuesta = _cliente_claude().messages.create(
        model=config.MODELO, max_tokens=max_tokens, system=system,
        output_config={"effort": "low"},
        messages=[{"role": "user", "content": mensaje}])
    texto = "".join(b.text for b in respuesta.content if b.type == "text").strip()
    if not texto:
        raise RuntimeError(f"Respuesta vacía de Claude (stop_reason={respuesta.stop_reason})")
    return texto


def motivo_falla(error):
    """Explica en palabras simples por qué no respondió Claude (nunca muestra llaves)."""
    texto = str(error).lower()
    if "credit balance" in texto:
        return "la cuenta de Claude se quedó sin saldo (recarga en console.anthropic.com → Plans & Billing)"
    if "falta anthropic_api_key" in texto:
        return "falta la llave de Claude (ANTHROPIC_API_KEY)"
    if "authentication" in texto or "api key" in texto or "api-key" in texto:
        return "la llave de Claude (ANTHROPIC_API_KEY) no es válida"
    if "respuesta vacía" in texto:
        return "Claude respondió sin texto"
    return f"Claude no respondió ({type(error).__name__})"


def extraer_json(texto):
    """Recupera el objeto JSON de un texto (a veces el modelo agrega palabras alrededor)."""
    inicio, fin = texto.find("{"), texto.rfind("}")
    if inicio == -1 or fin <= inicio:
        raise ValueError("El agente no devolvió JSON")
    return json.loads(texto[inicio:fin + 1])


def a_numero(valor):
    """Convierte '123.4', '-0.8%' o '1,234' en número; si no se puede, None."""
    try:
        return float(str(valor).replace("%", "").replace(",", ""))
    except (TypeError, ValueError):
        return None


def _redondear(valor, decimales=2):
    numero = a_numero(valor)
    return None if numero is None else round(numero, decimales)


# ----------------------------------------------------------------------
# IRIS · La Recolectora (Agente 1)
# ----------------------------------------------------------------------
# Iris ya no necesita IA: lee Yahoo Finance directamente con la librería yfinance (gratis y sin llave).
DATOS_DEMO = {
    "nombre": "Empresa ficticia (simulación)", "sector": "Tecnología", "moneda": "USD",
    "precio": 150.0, "cambio_pct": 1.2, "fecha_dato": "dato ficticio",
    "pe_ratio": 28.0, "beta": 1.25, "max_52s": 180.0, "min_52s": 120.0,
    "cap_mercado": None,
}


def ficha_demo(ticker, motivo):
    ficha = {"ticker": ticker, **DATOS_DEMO}
    ficha["fuente"] = f"DATOS DEMO, no son reales ({motivo})"
    return ficha


def datos_yahoo(ticker):
    """Pide a Yahoo Finance la información general de la acción (diccionario crudo de yfinance)."""
    import yfinance as yf
    return yf.Ticker(ticker).info or {}


def historial_yahoo(ticker, periodo="6mo"):
    """Precios de cierre de los últimos meses: lista de (fecha 'AAAA-MM-DD', cierre). Vacía si falla."""
    if config.MODO_SIMULACION:
        return []
    try:
        import yfinance as yf
        cierres = yf.Ticker(ticker).history(period=periodo)["Close"].dropna()
        return [(fecha.strftime("%Y-%m-%d"), round(float(valor), 2)) for fecha, valor in cierres.items()]
    except Exception:
        return []


def agente_recolector(ticker):
    """Devuelve (ficha, herramientas_usadas)."""
    if config.MODO_SIMULACION:
        return ficha_demo(ticker, "modo simulación"), []
    try:
        info = datos_yahoo(ticker)
        precio = info.get("currentPrice") or info.get("regularMarketPrice")
        if precio is None:
            raise ValueError("Yahoo Finance no tiene precio para ese ticker")
        momento = info.get("regularMarketTime")
        fecha = (datetime.fromtimestamp(momento, timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
                 if isinstance(momento, (int, float)) else None)
        ficha = {
            "ticker": ticker,
            "nombre": info.get("longName") or info.get("shortName"),
            "sector": info.get("sector"),
            "moneda": info.get("currency"),
            "precio": _redondear(precio),
            "cambio_pct": _redondear(info.get("regularMarketChangePercent")),
            "fecha_dato": fecha,
            "pe_ratio": _redondear(info.get("trailingPE")),
            "beta": _redondear(info.get("beta")),
            "max_52s": _redondear(info.get("fiftyTwoWeekHigh")),
            "min_52s": _redondear(info.get("fiftyTwoWeekLow")),
            "cap_mercado": info.get("marketCap"),
            "fuente": "Yahoo Finance",
        }
        return ficha, ["Yahoo Finance (yfinance)"]
    except Exception as error:                     # sin red, ticker inexistente o Yahoo saturado
        return ficha_demo(ticker, f"Yahoo Finance no respondió: {type(error).__name__}"), []


# ----------------------------------------------------------------------
# EULER · El Analista (Agente 2)
# ----------------------------------------------------------------------
def calcular_indicadores(ficha):
    """Cálculos deterministas (la IA no hace aritmética)."""
    precio, maximo, minimo = (a_numero(ficha.get(k)) for k in ("precio", "max_52s", "min_52s"))
    beta, pe = a_numero(ficha.get("beta")), a_numero(ficha.get("pe_ratio"))

    # Posición en el rango de 52 semanas: (P - min) / (max - min) × 100
    posicion = None
    if None not in (precio, maximo, minimo) and maximo > minimo:
        posicion = round((precio - minimo) / (maximo - minimo) * 100, 1)

    # Semáforo de beta (umbrales didácticos, no normativos)
    if beta is None:
        semaforo = "⚪ sin dato de beta"
    elif beta < 0.8:
        semaforo = "🟢 volatilidad baja"
    elif beta <= 1.2:
        semaforo = "🟡 volatilidad similar al mercado"
    else:
        semaforo = "🔴 volatilidad alta"

    return {"posicion_rango_52s_pct": posicion, "semaforo_beta": semaforo,
            "beta": beta, "pe_ratio": pe, "cambio_pct": a_numero(ficha.get("cambio_pct"))}


PROMPT_ANALISTA = """Eres Euler, el Analista (Agente 2). Recibes la ficha de Iris y unos indicadores ya calculados.
Tu personalidad: riguroso con los números y paciente para explicarlos.
NO recalcules ni cambies cifras. Interprétalas para un principiante.
Responde SOLO con JSON con las claves:
  lectura_precio (1 frase), lectura_riesgo (1 frase sobre beta),
  lectura_valuacion (1 frase sobre P/E, aclarando que depende del sector),
  pregunta_para_investigar (1 pregunta que el alumno debería investigar)"""


def lectura_simulada(ind):
    pos = ind["posicion_rango_52s_pct"]
    lectura_precio = ("No hay datos suficientes para ubicar el precio en su rango anual." if pos is None else
                      f"El precio está al {pos} % de su rango de 52 semanas (0 % = mínimo, 100 % = máximo).")
    return {
        "lectura_precio": lectura_precio,
        "lectura_riesgo": f"Semáforo de beta: {ind['semaforo_beta']}.",
        "lectura_valuacion": "El P/E solo se interpreta comparándolo con empresas del mismo sector.",
        "pregunta_para_investigar": "¿Cuál es el P/E promedio del sector de esta empresa?",
    }


def agente_analista(ficha):
    indicadores = calcular_indicadores(ficha)
    if config.MODO_SIMULACION:
        lectura = lectura_simulada(indicadores)
    else:
        entrada = json.dumps({"ficha": ficha, "indicadores": indicadores}, ensure_ascii=False)
        try:
            texto = llamar_claude(PROMPT_ANALISTA, entrada)
        except Exception as error:                 # sin saldo, llave inválida o sin red: no se cae
            lectura = lectura_simulada(indicadores)
            lectura["aviso"] = f"Lectura automática sin IA: {motivo_falla(error)}"
        else:
            try:
                lectura = extraer_json(texto)
            except ValueError:
                lectura = {"lectura_precio": texto[:300]}
    return {"ficha": ficha, "indicadores": indicadores, "lectura": lectura}


# ----------------------------------------------------------------------
# VERA · La Comunicadora (Agente 3)
# ----------------------------------------------------------------------
PROMPT_COMUNICADOR = f"""Eres Vera, la Comunicadora (Agente 3). Con el análisis de Euler, redacta una nota para Telegram.
Tu personalidad: clara, breve y honesta sobre los límites del análisis.
- Máximo 900 caracteres, español claro, 3 a 5 emojis como máximo.
- Estructura: título con ticker · cifras clave · semáforo de riesgo · interpretación · pregunta para investigar.
- Usa solo las cifras recibidas; si la fuente dice DEMO, adviértelo en la primera línea.
- Cierra SIEMPRE con: "{DESCARGO}"
Texto plano, sin Markdown."""


def nota_simulada(analisis, aviso=None):
    f, ind, lec = analisis["ficha"], analisis["indicadores"], analisis["lectura"]
    linea_aviso = f"⚠️ {aviso}\n" if aviso else ""
    return (f"{FIRMA_VERA}\n{linea_aviso}ℹ️ Fuente: {f.get('fuente', 'desconocida')}\n"
            f"📊 {f['ticker']} · {f.get('nombre') or 'sin nombre'}\n"
            f"Precio: {f.get('precio')} {f.get('moneda') or 'USD'} ({ind['cambio_pct']} % en el día)\n"
            f"Riesgo: {ind['semaforo_beta']} (beta {ind['beta']})\n"
            f"{lec.get('lectura_precio', '')}\n"
            f"{lec.get('lectura_valuacion', '')}\n"
            f"🔎 {lec.get('pregunta_para_investigar', '')}\n\n{DESCARGO}")


def agente_comunicador(analisis):
    if config.MODO_SIMULACION:
        return nota_simulada(analisis)
    try:
        texto = llamar_claude(PROMPT_COMUNICADOR, json.dumps(analisis, ensure_ascii=False))
    except Exception as error:                     # sin saldo, llave inválida o sin red: no se cae
        return nota_simulada(analisis, aviso=f"Nota sin IA: {motivo_falla(error)}")
    if DESCARGO not in texto:                      # garantía aunque el modelo lo olvide
        texto += f"\n\n{DESCARGO}"
    return f"{FIRMA_VERA}\n{texto}"
