"""Pruebas en modo simulación: verifican la cadena sin llaves ni internet.  Ejecutar: pytest -q"""
import json
import os

import pytest

os.environ["MODO_SIMULACION"] = "1"

from mesa import agentes, config, pipeline as pl          # noqa: E402
from mesa import comandos                                  # noqa: E402


@pytest.fixture(autouse=True)
def simulacion(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "MODO_SIMULACION", True)
    monkeypatch.setattr(config, "CARPETA_SALIDAS", str(tmp_path))
    # Nada sale a internet: los botones pasan por comandos.enviar (que cada prueba intercepta) y el PDF no se envía
    monkeypatch.setattr(comandos, "enviar_con_botones", lambda chat, texto: comandos.enviar(chat, texto))
    monkeypatch.setattr(comandos, "enviar_documento", lambda chat, ruta, leyenda="": None)


def test_formula_posicion_rango_52_semanas():
    ind = agentes.calcular_indicadores({"precio": "250.5", "max_52s": "300", "min_52s": "200", "beta": "0.7"})
    assert ind["posicion_rango_52s_pct"] == 50.5          # (250.5-200)/(300-200)*100
    assert ind["semaforo_beta"].startswith("🟢")


@pytest.mark.parametrize("beta, color", [(0.5, "🟢"), (0.8, "🟡"), (1.2, "🟡"), (1.3, "🔴"), (None, "⚪")])
def test_semaforo_beta(beta, color):
    assert agentes.calcular_indicadores({"beta": beta})["semaforo_beta"].startswith(color)


def test_datos_faltantes_no_rompen_el_calculo():
    ind = agentes.calcular_indicadores({"precio": None, "max_52s": "100", "min_52s": "100"})
    assert ind["posicion_rango_52s_pct"] is None


def test_extraer_json_con_texto_alrededor():
    assert agentes.extraer_json('Aquí tienes: {"a": 1} listo')["a"] == 1
    with pytest.raises(ValueError):
        agentes.extraer_json("sin json")


@pytest.mark.parametrize("entrada, esperado", [(" aapl ", "AAPL"), ("brk.b", "BRK.B")])
def test_ticker_valido(entrada, esperado):
    assert pl.normalizar_ticker(entrada) == esperado


@pytest.mark.parametrize("entrada", ["", "AAPL; rm -rf", "ACCIONMUYLARGAXYZ"])
def test_ticker_invalido(entrada):
    with pytest.raises(ValueError):
        pl.normalizar_ticker(entrada)


def test_cadena_completa_output_es_input():
    avisos = []
    r = pl.pipeline("msft", avisar=avisos.append)
    assert r["entrega_2_analisis"]["ficha"] == r["entrega_1_ficha"]       # 1 → 2
    assert r["entrega_1_ficha"]["ticker"] in r["entrega_3_nota"]          # 2 → 3
    assert agentes.DESCARGO in r["entrega_3_nota"]
    assert any("Entrega 1→2" in a for a in avisos) and any("Entrega 2→3" in a for a in avisos)
    with open(r["archivo"], encoding="utf-8") as f:
        assert json.load(f)["ticker"] == "MSFT"


YAHOO_FALSO = {"longName": "IBM Corp", "sector": "Technology", "currency": "USD", "currentPrice": 250.5,
               "regularMarketChangePercent": -0.8, "trailingPE": 40.1, "beta": 0.7,
               "fiftyTwoWeekHigh": 300, "fiftyTwoWeekLow": 200, "marketCap": 2.3e11,
               "regularMarketTime": 1796763601}


def test_yahoo_caido_usa_respaldo_demo(monkeypatch):
    monkeypatch.setattr(config, "MODO_SIMULACION", False)

    def falla(*args, **kwargs):
        raise ConnectionError("sin red")
    monkeypatch.setattr(agentes, "datos_yahoo", falla)
    ficha, herramientas = agentes.agente_recolector("AAPL")
    assert "DEMO" in ficha["fuente"] and "Yahoo" in ficha["fuente"] and herramientas == []


def test_ticker_sin_precio_usa_respaldo_demo(monkeypatch):
    monkeypatch.setattr(config, "MODO_SIMULACION", False)
    monkeypatch.setattr(agentes, "datos_yahoo", lambda t: {"longName": "Nada"})
    ficha, _ = agentes.agente_recolector("NOEXISTE")
    assert "DEMO" in ficha["fuente"]


def test_iris_convierte_datos_de_yahoo_en_ficha(monkeypatch):
    monkeypatch.setattr(config, "MODO_SIMULACION", False)
    monkeypatch.setattr(agentes, "datos_yahoo", lambda t: YAHOO_FALSO)
    ficha, herramientas = agentes.agente_recolector("IBM")
    assert ficha["fuente"] == "Yahoo Finance" and herramientas == ["Yahoo Finance (yfinance)"]
    assert (ficha["precio"], ficha["max_52s"], ficha["min_52s"], ficha["moneda"]) == (250.5, 300, 200, "USD")
    assert ficha["fecha_dato"].endswith("UTC")


def test_agentes_reales_encadenan_con_claude_simulado(monkeypatch):
    """Imita Yahoo y las respuestas de Claude para revisar el camino 'real' sin gastar saldo."""
    monkeypatch.setattr(config, "MODO_SIMULACION", False)
    monkeypatch.setattr(agentes, "datos_yahoo", lambda t: YAHOO_FALSO)
    monkeypatch.setattr(agentes, "historial_yahoo", lambda t: [])

    def claude_falso(system, mensaje, max_tokens=900):
        if "Analista" in system:
            datos = json.loads(mensaje)
            assert datos["indicadores"]["posicion_rango_52s_pct"] == 50.5   # recibió la entrega 1
            return '{"lectura_precio":"a","lectura_riesgo":"b","lectura_valuacion":"c","pregunta_para_investigar":"d"}'
        assert '"lectura_precio": "a"' in mensaje                           # recibió la entrega 2
        return "IBM: nota sin descargo"

    monkeypatch.setattr(agentes, "llamar_claude", claude_falso)
    r = pl.pipeline("IBM", avisar=lambda t: None)
    assert r["herramientas"] == ["Yahoo Finance (yfinance)"]
    assert r["entrega_1_ficha"]["fuente"] == "Yahoo Finance"
    assert r["entrega_3_nota"].endswith(agentes.DESCARGO)                   # el descargo se garantiza


def test_cada_analisis_genera_un_pdf():
    r = pl.pipeline("AAPL", avisar=lambda t: None)
    assert r["pdf"].endswith(".pdf")
    with open(r["pdf"], "rb") as f:
        assert f.read(5) == b"%PDF-"


def test_pdf_con_grafica_y_textos_con_emojis(monkeypatch, tmp_path):
    """El PDF aguanta emojis (se limpian) y dibuja la gráfica cuando hay historial."""
    from mesa import reporte_pdf
    monkeypatch.setattr(reporte_pdf, "historial_yahoo", lambda t: [("2026-06-01", 100.0), ("2026-12-01", 120.5)])
    ficha = {"ticker": "IBM", **{k: v for k, v in agentes.DATOS_DEMO.items()}, "fuente": "Yahoo Finance"}
    analisis = agentes.agente_analista(ficha)
    resultado = {"modo": "REAL", "fecha_utc": "2026-12-09T03:00:00+00:00", "entrega_1_ficha": ficha,
                 "entrega_2_analisis": analisis, "entrega_3_nota": "✍️ Vera 📊 nota → prueba"}
    ruta = reporte_pdf.generar_pdf(resultado, str(tmp_path))
    assert ruta.endswith("IBM_20261209T030000.pdf")
    assert reporte_pdf.limpiar("📊 Precio → alto") == "Precio -> alto"


def test_bot_ignora_chats_ajenos_y_responde_ayuda(monkeypatch):
    enviados = []
    monkeypatch.setattr(comandos, "enviar", lambda chat, texto: enviados.append((chat, texto)))
    monkeypatch.setattr(config, "TELEGRAM_CHAT_ID", "111")
    assert comandos.atender({"chat": {"id": 999}, "text": "/analiza AAPL"}) is None
    assert enviados[-1][1] == "Este bot es privado."
    comandos.atender({"chat": {"id": 111}, "text": "hola"})
    assert "Mesa Financiera" in enviados[-1][1]
    r = comandos.atender({"chat": {"id": 111}, "text": "/analiza aapl"})
    assert r["ticker"] == "AAPL" and agentes.DESCARGO in enviados[-1][1]


def test_menu_muestra_botones_y_el_pdf_llega_al_chat(monkeypatch):
    botones, documentos = [], []
    monkeypatch.setattr(config, "TELEGRAM_CHAT_ID", "111")
    monkeypatch.setattr(comandos, "enviar", lambda chat, texto: None)
    monkeypatch.setattr(comandos, "enviar_con_botones", lambda chat, texto: botones.append(texto))
    monkeypatch.setattr(comandos, "enviar_documento", lambda chat, ruta, leyenda="": documentos.append(ruta))
    for texto in ("/start", "/menu", "/menu@MiBot"):
        comandos.atender({"chat": {"id": 111}, "text": texto})
    assert len(botones) == 3 and all("Menú" in b for b in botones)
    comandos.atender({"chat": {"id": 111}, "text": "/analiza@MiBot msft"})
    assert len(documentos) == 1 and documentos[0].endswith(".pdf")


def test_menu_de_telegram_tiene_los_comandos():
    from mesa.telegram_io import BOTONES_RAPIDOS, COMANDOS_MENU
    assert [c for c, _ in COMANDOS_MENU] == ["analiza", "menu", "ayuda"]
    assert all(b.startswith("/") for fila in BOTONES_RAPIDOS for b in fila)


def test_revision_de_github_actions_atiende_y_confirma(monkeypatch):
    """Simula la corrida de GitHub Actions: 4 mensajes pendientes, límite de 3 por revisión."""
    import revisar_telegram as rt
    pendientes = [{"update_id": i, "message": {"chat": {"id": 111}, "text": t}}
                  for i, t in enumerate(["/analiza AAPL", "hola", "/analiza MSFT", "/analiza NVDA"], start=10)]
    confirmados, enviados = [], []
    monkeypatch.setattr(config, "TELEGRAM_CHAT_ID", "111")
    monkeypatch.setattr(config, "MAX_ANALISIS_POR_RUN", 3)
    monkeypatch.setattr(config, "TELEGRAM_BOT_TOKEN", "token-de-prueba")
    monkeypatch.setattr(rt, "verificar_bot", lambda: "bot_prueba")
    monkeypatch.setattr(rt, "preparar_polling", lambda: None)
    monkeypatch.setattr(rt, "configurar_menu", lambda: None)
    monkeypatch.setattr(rt, "obtener_mensajes", lambda: pendientes)
    monkeypatch.setattr(rt, "confirmar_leidos", confirmados.append)
    monkeypatch.setattr(comandos, "enviar", lambda chat, texto: enviados.append(texto))
    rt.main()
    assert confirmados == [10, 11, 12]                      # NVDA queda para la siguiente revisión
    assert sum(agentes.DESCARGO in t for t in enviados) == 2  # AAPL y MSFT recibieron su nota


def test_revision_sin_token_termina_sin_error(monkeypatch, capsys):
    """Una copia de la plantilla sin Secrets no debe marcar error en Actions cada 10 minutos."""
    import revisar_telegram as rt
    monkeypatch.setattr(config, "TELEGRAM_BOT_TOKEN", "")
    rt.main()
    assert "nada que revisar" in capsys.readouterr().out


def test_los_agentes_se_presentan_con_su_nombre():
    """Los nombres del mockup (Batuta, Iris, Euler, Vera) aparecen en Telegram."""
    avisos = []
    r = pl.pipeline("AAPL", avisar=avisos.append)
    texto = "\n".join(avisos)
    for nombre in ("Batuta", "Iris", "Euler", "Vera"):
        assert nombre in texto
    assert r["entrega_3_nota"].startswith(agentes.FIRMA_VERA)


def test_claude_sin_saldo_no_tumba_la_cadena(monkeypatch):
    """Si la cuenta de Claude se queda sin saldo, la nota llega con aviso en vez de que todo se caiga."""
    monkeypatch.setattr(config, "MODO_SIMULACION", False)

    def sin_saldo(*args, **kwargs):
        raise RuntimeError("400 Your credit balance is too low to access the Anthropic API.")
    monkeypatch.setattr(agentes, "llamar_claude", sin_saldo)
    monkeypatch.setattr(agentes, "datos_yahoo", lambda t: YAHOO_FALSO)
    monkeypatch.setattr(agentes, "historial_yahoo", lambda t: [])
    r = pl.pipeline("AAPL", avisar=lambda t: None)
    nota = r["entrega_3_nota"]
    assert nota.startswith(agentes.FIRMA_VERA) and nota.endswith(agentes.DESCARGO)
    assert "sin saldo" in nota and "Yahoo Finance" in nota          # datos reales aunque Claude falle
    assert r["pdf"].endswith(".pdf")
    assert "sin saldo" in r["entrega_2_analisis"]["lectura"]["aviso"]


def test_claude_con_respuesta_vacia_usa_respaldo(monkeypatch):
    """Si Claude gasta todo en pensar y no escribe texto, la nota no llega vacía."""
    from types import SimpleNamespace as NS
    monkeypatch.setattr(config, "MODO_SIMULACION", False)
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "llave-de-prueba")
    pedidos = []

    class ClienteFalso:
        class messages:
            @staticmethod
            def create(**kwargs):
                pedidos.append(kwargs)
                return NS(content=[NS(type="thinking", thinking="")], stop_reason="max_tokens")
    monkeypatch.setattr(agentes, "_cliente_claude", lambda: ClienteFalso)
    monkeypatch.setattr(agentes, "datos_yahoo", lambda t: YAHOO_FALSO)
    monkeypatch.setattr(agentes, "historial_yahoo", lambda t: [])
    r = pl.pipeline("AAPL", avisar=lambda t: None)
    nota = r["entrega_3_nota"]
    assert "sin texto" in nota and "Precio:" in nota and nota.endswith(agentes.DESCARGO)
    assert all(p["max_tokens"] >= 4000 and p["output_config"] == {"effort": "low"} for p in pedidos)
