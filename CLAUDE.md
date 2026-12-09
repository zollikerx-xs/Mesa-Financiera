# Mesa Financiera en Telegram · instrucciones para Claude Code

Las instrucciones completas están en AGENTS.md (compartidas con Codex):
@AGENTS.md

## Extras de Claude Code
- `/analiza AAPL` es un comando de este proyecto (`.claude/commands/analiza.md`): ejecuta la cadena en la terminal.
- Iris (Agente 1) toma los datos de **Yahoo Finance** con la librería `yfinance`: no necesita llave ni servidor MCP.
  Para comparar a mano la ficha de Iris con los datos crudos, pídele a Claude Code que ejecute:
  `python -c "import yfinance as yf; print(yf.Ticker('AAPL').info['currentPrice'])"`.
- `.mcp.json` queda vacío a propósito: el proyecto ya no usa el servidor MCP de Alpha Vantage.
