"""Reporte en PDF de cada análisis, con una paleta de colores fríos (azules, celestes y turquesa).

Lo arma Batuta al final de la cadena: junta la ficha de Iris, los cálculos de Euler y la nota de Vera.
Usa fpdf2 (sin programas externos). Las letras base del PDF no tienen emojis, por eso se limpian.
"""
import os
import re

from fpdf import FPDF

from .agentes import DESCARGO, historial_yahoo

# Paleta fría · (R, G, B)
MARINO = (11, 37, 69)         # encabezado y títulos
ACERO = (19, 64, 116)         # línea de la gráfica y acentos
AZUL_MEDIO = (62, 108, 158)   # texto secundario
CELESTE = (141, 169, 196)     # bordes y rejilla
HIELO = (238, 244, 248)       # fondos de tarjetas
TURQUESA = (42, 157, 143)     # marcador y señal positiva
INDIGO = (94, 84, 142)        # señal de cuidado (volatilidad alta, caída)
TINTA = (27, 38, 49)          # texto principal
BLANCO = (255, 255, 255)

_REEMPLAZOS = {"→": "->", "←": "<-", "—": "-", "–": "-", "“": '"', "”": '"', "‘": "'", "’": "'",
               "…": "...", "•": "-", "≈": "~", "≥": ">=", "≤": "<="}


def limpiar(texto):
    """Deja solo caracteres que las letras base del PDF saben dibujar (acentos sí, emojis no)."""
    texto = str(texto if texto is not None else "")
    for original, nuevo in _REEMPLAZOS.items():
        texto = texto.replace(original, nuevo)
    texto = texto.encode("latin-1", "ignore").decode("latin-1")
    lineas = [re.sub(r"[ \t]+", " ", linea).strip() for linea in texto.split("\n")]
    return "\n".join(lineas).strip()


def _numero(valor, decimales=2, sufijo=""):
    if valor is None:
        return "s/d"
    try:
        return f"{float(valor):,.{decimales}f}{sufijo}"
    except (TypeError, ValueError):
        return limpiar(valor)


def _cap_mercado(valor, moneda):
    try:
        valor = float(valor)
    except (TypeError, ValueError):
        return "s/d"
    for limite, letra in ((1e12, "billones"), (1e9, "mil millones"), (1e6, "millones")):
        if valor >= limite:
            return f"{valor / limite:,.2f} {letra} {moneda}"
    return f"{valor:,.0f} {moneda}"


class _Reporte(FPDF):
    def footer(self):
        self.set_y(-14)
        self.set_draw_color(*CELESTE)
        self.line(15, self.get_y(), 195, self.get_y())
        self.set_font("Helvetica", "", 7.5)
        self.set_text_color(*AZUL_MEDIO)
        self.cell(0, 6, limpiar(f"Mesa Financiera · Batuta, Iris, Euler y Vera · {DESCARGO}"), align="L")
        self.cell(0, 6, f"Página {self.page_no()}", align="R")


def _titulo_seccion(pdf, texto):
    pdf.ln(1.5)
    pdf.set_fill_color(*TURQUESA)
    pdf.rect(15, pdf.get_y() + 1, 1.6, 5, style="F")
    pdf.set_x(19)
    pdf.set_font("Helvetica", "B", 11.5)
    pdf.set_text_color(*MARINO)
    pdf.cell(0, 7, limpiar(texto), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(1)


def _tarjeta(pdf, x, y, ancho, etiqueta, valor, color_valor=MARINO):
    pdf.set_fill_color(*HIELO)
    pdf.set_draw_color(*CELESTE)
    pdf.rect(x, y, ancho, 19, style="DF", round_corners=True, corner_radius=2)
    pdf.set_xy(x + 3, y + 2.5)
    pdf.set_font("Helvetica", "", 8)
    pdf.set_text_color(*AZUL_MEDIO)
    pdf.cell(ancho - 6, 4, limpiar(etiqueta))
    pdf.set_xy(x + 3, y + 8)
    pdf.set_font("Helvetica", "B", 13)
    pdf.set_text_color(*color_valor)
    pdf.cell(ancho - 6, 8, limpiar(valor))


def _barra_rango(pdf, ficha, indicadores):
    """Rango de 52 semanas: dónde está el precio entre el mínimo y el máximo del año."""
    posicion = indicadores.get("posicion_rango_52s_pct")
    x, ancho = 25, 160
    y = pdf.get_y() + 4
    pdf.set_fill_color(*HIELO)
    pdf.set_draw_color(*CELESTE)
    pdf.rect(x, y, ancho, 4, style="DF", round_corners=True, corner_radius=2)
    if posicion is not None:
        avance = max(0.0, min(100.0, posicion)) / 100 * ancho
        pdf.set_fill_color(*ACERO)
        if avance > 0:
            pdf.rect(x, y, max(avance, 2), 4, style="F", round_corners=True, corner_radius=2)
        pdf.set_fill_color(*TURQUESA)
        pdf.set_draw_color(*BLANCO)
        pdf.set_line_width(0.6)
        pdf.ellipse(x + avance - 2.6, y - 0.6, 5.2, 5.2, style="DF")
        pdf.set_line_width(0.2)
    pdf.set_font("Helvetica", "", 8)
    pdf.set_text_color(*AZUL_MEDIO)
    pdf.set_xy(x, y + 6)
    pdf.cell(60, 4, limpiar(f"Mínimo 52 sem: {_numero(ficha.get('min_52s'))}"))
    pdf.set_xy(x + ancho - 60, y + 6)
    pdf.cell(60, 4, limpiar(f"Máximo 52 sem: {_numero(ficha.get('max_52s'))}"), align="R")
    pdf.set_xy(x + 60, y + 6)
    pdf.set_font("Helvetica", "B", 8.5)
    pdf.set_text_color(*TINTA)
    texto = ("Sin datos suficientes" if posicion is None else f"Precio al {posicion} % de su rango anual")
    pdf.cell(ancho - 120, 4, limpiar(texto), align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.set_y(y + 12)


def _grafica(pdf, historial, moneda):
    """Línea de precios de cierre de los últimos 6 meses (una sola serie: sin leyenda)."""
    x0, y0, ancho, alto = 27, pdf.get_y() + 2, 165, 36
    if len(historial) < 2:
        pdf.set_fill_color(*HIELO)
        pdf.rect(15, y0, 180, 20, style="F", round_corners=True, corner_radius=2)
        pdf.set_xy(15, y0 + 7)
        pdf.set_font("Helvetica", "I", 9)
        pdf.set_text_color(*AZUL_MEDIO)
        pdf.cell(180, 6, "Gráfica no disponible (modo simulación o Yahoo Finance sin historial).", align="C")
        pdf.set_y(y0 + 24)
        return
    precios = [p for _, p in historial]
    minimo, maximo = min(precios), max(precios)
    margen = (maximo - minimo) * 0.08 or 1
    bajo, alto_v = minimo - margen, maximo + margen

    def punto(i, precio):
        return (x0 + i / (len(precios) - 1) * ancho, y0 + alto - (precio - bajo) / (alto_v - bajo) * alto)

    # Rejilla discreta y escala
    pdf.set_font("Helvetica", "", 7)
    pdf.set_line_width(0.15)
    for k in range(5):
        valor = bajo + (alto_v - bajo) * k / 4
        y = y0 + alto - alto * k / 4
        pdf.set_draw_color(*HIELO if k else CELESTE)
        pdf.line(x0, y, x0 + ancho, y)
        pdf.set_text_color(*AZUL_MEDIO)
        pdf.set_xy(12, y - 2)
        pdf.cell(14, 4, _numero(valor, 0), align="R")
    # Área suave bajo la línea y la línea
    puntos = [punto(i, p) for i, p in enumerate(precios)]
    pdf.set_fill_color(*HIELO)
    pdf.polygon([(x0, y0 + alto)] + puntos + [(x0 + ancho, y0 + alto)], style="F")
    pdf.set_draw_color(*ACERO)
    pdf.set_line_width(0.7)
    pdf.polyline(puntos)
    pdf.set_line_width(0.2)
    # Marcador y etiqueta del último cierre
    ux, uy = puntos[-1]
    pdf.set_fill_color(*TURQUESA)
    pdf.set_draw_color(*BLANCO)
    pdf.set_line_width(0.5)
    pdf.ellipse(ux - 1.6, uy - 1.6, 3.2, 3.2, style="DF")
    pdf.set_line_width(0.2)
    # Fechas extremas y último cierre (debajo de la gráfica, sin tapar la línea)
    pdf.set_font("Helvetica", "", 7)
    pdf.set_text_color(*AZUL_MEDIO)
    pdf.set_xy(x0, y0 + alto + 1)
    pdf.cell(40, 4, historial[0][0])
    pdf.set_xy(x0 + ancho - 40, y0 + alto + 1)
    pdf.cell(40, 4, historial[-1][0], align="R")
    pdf.set_xy(x0 + 40, y0 + alto + 1)
    pdf.set_font("Helvetica", "B", 7.5)
    pdf.set_text_color(*TINTA)
    pdf.cell(ancho - 80, 4, f"Último cierre: {_numero(precios[-1])} {moneda}  (punto turquesa)", align="C")
    pdf.set_y(y0 + alto + 7)


def _parrafo(pdf, etiqueta, texto):
    if not texto:
        return
    pdf.set_x(15)
    pdf.set_font("Helvetica", "B", 9)
    pdf.set_text_color(*ACERO)
    pdf.cell(0, 4.5, limpiar(etiqueta), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 9)
    pdf.set_text_color(*TINTA)
    pdf.multi_cell(180, 4.5, limpiar(texto), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(1)


def generar_pdf(resultado, carpeta):
    """Crea el PDF del análisis y devuelve su ruta."""
    ficha = resultado["entrega_1_ficha"]
    analisis = resultado["entrega_2_analisis"]
    indicadores, lectura = analisis["indicadores"], analisis["lectura"]
    moneda = ficha.get("moneda") or "USD"
    es_demo = "DEMO" in str(ficha.get("fuente", ""))

    pdf = _Reporte(format="A4")
    pdf.set_auto_page_break(auto=True, margin=18)
    pdf.set_margins(15, 15, 15)
    pdf.add_page()
    pdf.set_title(limpiar(f"Mesa Financiera · {ficha['ticker']}"))
    pdf.set_author("Mesa Financiera (Batuta, Iris, Euler y Vera)")

    # Encabezado
    pdf.set_fill_color(*MARINO)
    pdf.rect(0, 0, 210, 38, style="F")
    pdf.set_fill_color(*TURQUESA)
    pdf.rect(0, 38, 210, 1.4, style="F")
    pdf.set_xy(15, 9)
    pdf.set_font("Helvetica", "", 9)
    pdf.set_text_color(*CELESTE)
    pdf.cell(0, 5, "MESA FINANCIERA · REPORTE DE ANÁLISIS", new_x="LMARGIN", new_y="NEXT")
    pdf.set_x(15)
    pdf.set_font("Helvetica", "B", 22)
    pdf.set_text_color(*BLANCO)
    pdf.cell(0, 11, limpiar(f"{ficha['ticker']} · {ficha.get('nombre') or 'sin nombre'}")[:60],
             new_x="LMARGIN", new_y="NEXT")
    pdf.set_x(15)
    pdf.set_font("Helvetica", "", 9)
    pdf.set_text_color(*CELESTE)
    generado = resultado["fecha_utc"][:16].replace("T", " ") + " UTC"
    pdf.cell(0, 6, limpiar(f"Sector: {ficha.get('sector') or 's/d'}   ·   Dato: {ficha.get('fecha_dato') or 's/d'}"
                           f"   ·   Modo {resultado['modo']}   ·   Generado {generado}"))
    pdf.set_y(44)

    if es_demo:
        pdf.set_fill_color(*HIELO)
        pdf.set_draw_color(*INDIGO)
        pdf.set_text_color(*INDIGO)
        pdf.set_font("Helvetica", "B", 9)
        pdf.multi_cell(180, 6, limpiar(f"Atención: {ficha.get('fuente')}"), border=1, fill=True,
                       new_x="LMARGIN", new_y="NEXT")
        pdf.ln(2)

    # Tarjetas de cifras clave
    cambio = indicadores.get("cambio_pct")
    color_cambio = TURQUESA if (cambio or 0) >= 0 else INDIGO
    beta = indicadores.get("beta")
    color_beta = INDIGO if beta is not None and beta > 1.2 else (TURQUESA if beta is not None and beta < 0.8 else ACERO)
    y = pdf.get_y()
    ancho = 42.75
    _tarjeta(pdf, 15, y, ancho, f"Precio ({moneda})", _numero(ficha.get("precio")))
    _tarjeta(pdf, 15 + (ancho + 3), y, ancho, "Cambio del día",
             "s/d" if cambio is None else f"{cambio:+.2f} %", color_cambio)
    _tarjeta(pdf, 15 + 2 * (ancho + 3), y, ancho, "P/E (precio/utilidad)", _numero(indicadores.get("pe_ratio")))
    _tarjeta(pdf, 15 + 3 * (ancho + 3), y, ancho, "Beta (volatilidad)", _numero(beta), color_beta)
    pdf.set_y(y + 22)
    pdf.set_font("Helvetica", "", 8.5)
    pdf.set_text_color(*AZUL_MEDIO)
    pdf.cell(0, 5, limpiar(f"Semáforo de beta: {indicadores.get('semaforo_beta')}   ·   "
                           f"Capitalización: {_cap_mercado(ficha.get('cap_mercado'), moneda)}"),
             new_x="LMARGIN", new_y="NEXT")

    _titulo_seccion(pdf, "Rango de 52 semanas (calculado por Python)")
    _barra_rango(pdf, ficha, indicadores)

    _titulo_seccion(pdf, f"Precio de cierre, últimos 6 meses ({moneda})")
    _grafica(pdf, historial_yahoo(ficha["ticker"]) if not es_demo else [], moneda)

    _titulo_seccion(pdf, "Lectura de Euler · El Analista")
    if lectura.get("aviso"):
        _parrafo(pdf, "Aviso", lectura["aviso"])
    _parrafo(pdf, "Precio", lectura.get("lectura_precio"))
    _parrafo(pdf, "Riesgo", lectura.get("lectura_riesgo"))
    _parrafo(pdf, "Valuación", lectura.get("lectura_valuacion"))
    _parrafo(pdf, "Para investigar", lectura.get("pregunta_para_investigar"))

    _titulo_seccion(pdf, "Nota de Vera · La Comunicadora")
    nota = limpiar(resultado["entrega_3_nota"]).split("\n")
    if nota and nota[0].startswith("Vera"):          # la firma ya va en el título de la sección
        nota = nota[1:]
    pdf.set_font("Helvetica", "", 9)
    pdf.set_text_color(*TINTA)
    pdf.set_fill_color(*HIELO)
    pdf.multi_cell(180, 4.6, "\n".join(nota).strip(), fill=True, padding=3,
                   new_x="LMARGIN", new_y="NEXT")

    pdf.ln(2)
    pdf.set_font("Helvetica", "I", 7.5)
    pdf.set_text_color(*AZUL_MEDIO)
    pdf.multi_cell(180, 4, limpiar(f"Fuente de datos: {ficha.get('fuente')}. Los cálculos los hace Python; "
                                   "la IA solo interpreta."), new_x="LMARGIN", new_y="NEXT")

    os.makedirs(carpeta, exist_ok=True)
    sello = resultado["fecha_utc"].replace(":", "").replace("-", "")[:15]
    ruta = os.path.join(carpeta, f"{ficha['ticker']}_{sello}.pdf")
    pdf.output(ruta)
    return ruta
