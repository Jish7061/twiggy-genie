# Twiggy Genie — System Architecture

## High-Level Architecture
```text
[Genie Web UI (HTML/CSS/JS + Voice)]  <--SSE Stream-->  [FastAPI Backend (/api/*)]
                                                              |
[Claude / Cursor / MCP Inspector]      <--Bearer HTTP-->  [MCP Server (/mcp)]
                                                              |
                                                   [Guardrails Engine (M5)]
                                                              |
                                                   [SQLite / SQLAlchemy DB]
