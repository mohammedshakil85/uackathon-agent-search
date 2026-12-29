# Quackathon Local Agent Search

Local agentic search daemon (`app.py` on `127.0.0.1:5056`) + zero-dependency stdio JSON-RPC MCP wrapper (`mcp_server.py`) for OpenCode.

## What It Solves
- **Token bloat reduction:** Slices docs/pages to relevant sections (`28,634` -> `23` tokens, `99.9%` savings on API rate limits).
- **Claim backing verification:** Checks cited sources and flags unsupported claims as `dropped_unbacked`.
- **Prompt-injection stripping:** Strips hidden directives and emits `prompt_injection_stripped`.

## Run
1. Start backend: `python .\app.py`
2. Open demo UI: `http://127.0.0.1:5056/demo`
3. Register MCP in `%USERPROFILE%\.config\opencode\opencode.json`:
```json
{
  "$schema": "[https://opencode.ai/config.json](https://opencode.ai/config.json)",
  "mcp": {
    "quackathon-agent-search": {
      "type": "local",
      "command": ["python", "C:\\Users\\admin\\quackathon-agent-search\\mcp_server.py"],
      "enabled": true
    }
  }
}