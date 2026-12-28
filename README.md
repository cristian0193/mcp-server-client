# MCP Server + Clients: laboratorio académico

Laboratorio para entender el **Model Context Protocol (MCP)** construyendo las dos partes: un
**server** en Python que expone una biblioteca en **SQLite**, y **varios clients** distintos
conectados a él al mismo tiempo.

## La idea

MCP es un protocolo abierto que define cómo una aplicación con un LLM descubre y usa herramientas y
datos externos. La lógica se expone una sola vez en un server y la puede usar cualquier client
compatible, sin escribir una integración para cada aplicación.

Este repo lo demuestra con un caso pequeño: buscar, prestar y devolver libros. Con él puedes comprobar que:

- **El protocolo no depende del lenguaje:** un client Go y uno Python usan el mismo server Python.
- **Un server atiende a muchos clients:** todos comparten la misma base, y un préstamo hecho desde uno
  se ve en los demás.
- **La concurrencia importa:** si dos clients piden a la vez la última copia, solo uno la consigue.
- **MCP es un adaptador:** la lógica de negocio (`server/db.py`) no sabe nada de MCP.
- **El LLM es opcional:** los clients Python y Go llaman a las tools sin ningún LLM; Claude Code
  las usa decidiendo por sí mismo cuál invocar.

Está pensado para quien programa y quiere ver MCP por dentro. Todo funciona **sin la API de Claude de
pago**: el LLM en el ciclo es Claude Code (con tu suscripción). El agente propio de `clients/agent/` es
opcional y sí consume créditos de la API.

> **Solo para uso local y educativo.** El server no tiene autenticación y escucha en `127.0.0.1`; no lo
> expongas a internet. Los socios y correos de ejemplo son ficticios.

## Arquitectura

```
                   ┌──────────── MCP Server "library" (Python, mcp 2.x) ────────────┐
 MCP Inspector ───►│ Tools:     search_books, get_book, lend_book, return_book,      │
 Claude Code   ───►│            list_loans, run_readonly_sql                         │──► SQLite
 Client Python ───►│ Resources: library://schema, library://stats,                   │   library.db
 Client Go     ───►│            library://books/{id}                                 │
 Agente Claude ───►│ Prompts:   recommend_books                                      │
                   └──────────── http://127.0.0.1:8000/mcp (Streamable HTTP) ───────┘
```

## 1. Conceptos clave

| Concepto | Qué es | En este proyecto |
|---|---|---|
| **Host** | La aplicación con el LLM que el usuario usa | Claude Code, Claude Desktop, `clients/agent` |
| **Client** | Conexión 1:1 que el host abre hacia un server | `Client(...)` en Python, `mcp.NewClient` en Go |
| **Server** | Proceso que expone capacidades | `server/library_server.py` |
| **Tool** | Acción que *el modelo* decide invocar | `lend_book`, `run_readonly_sql`… |
| **Resource** | Dato de solo lectura que *la aplicación* lee | `library://schema` |
| **Prompt** | Plantilla que *el usuario* elige | `recommend_books` |
| **Transporte** | Cómo viajan los mensajes JSON-RPC | `stdio` (un client, subproceso) o **Streamable HTTP** (muchos clients, un server) |

**¿Por qué Streamable HTTP?** Con `stdio` cada client lanza su propia copia del server. Con HTTP
hay *un* proceso server y N clients compartiendo el mismo estado (la misma base). Eso es lo que
permite ver concurrencia real.

**¿Python o Go?** Python es el lenguaje más usado en MCP (el SDK oficial incluye lo que antes era
FastMCP; en `mcp` 2.x se llama `MCPServer`). Go tiene SDK oficial (`modelcontextprotocol/go-sdk`) y
es buena opción para servers ligeros en producción. Aquí el server está en Python y hay un client
en Go para comprobar que ambos hablan el mismo protocolo.

## 2. Estructura

```
server/library_server.py   MCP server (tools, resources, prompts, logging de qué client llama)
server/db.py               lógica de negocio SQLite (sin MCP), préstamos atómicos
server/seed.sql            esquema + datos de ejemplo
clients/python_cli/        client Python (demo + prueba de concurrencia --race)
clients/go_client/         client Go con el SDK oficial
clients/agent/             host propio: Claude + MCP client (bucle tool_use manual)
.mcp.json                  registra el server en Claude Code (HTTP)
config/claude_desktop_config.example.json   registro para Claude Desktop (stdio)
```

## 3. Instalación (Windows / PowerShell)

```powershell
git clone https://github.com/cristian0193/mcp-server-client.git
cd mcp-server-client
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Go 1.25+ para el client Go y Node 18+ para el Inspector.

## 4. Levantar el server (terminal 1)

```powershell
.\.venv\Scripts\python.exe server\library_server.py --reset
```

`--reset` recrea `server/library.db`. Cada llamada aparece en el log con el client que la hizo:

```
[library] client=python-cli/1.0   tool=lend_book   args={"book_id": 13, "member_id": 2}
[library] client=go-client/1.0    tool=list_loans  args={"active_only": true}
```

## 5. Conectar los clients (cada uno en otra terminal, todos a la vez)

### a) MCP Inspector: validación visual (herramienta externa oficial)
```powershell
npx @modelcontextprotocol/inspector
```
En la web que se abre: transporte **Streamable HTTP**, URL `http://127.0.0.1:8000/mcp`, *Connect*.
Pestañas *Tools / Resources / Prompts* para invocar todo a mano y ver el JSON-RPC crudo.

### b) Client Python
```powershell
.\.venv\Scripts\python.exe clients\python_cli\client.py
.\.venv\Scripts\python.exe clients\python_cli\client.py --race
```
`--race` abre dos clients que piden a la vez la única copia de *El Aleph*: solo uno lo consigue
gracias a la transacción `BEGIN IMMEDIATE` en `db.lend_book`.

### c) Client Go
```powershell
cd clients\go_client
go run . -query "García Márquez"
```

### d) Claude Code: el host con LLM recomendado (sin costo extra)
Claude Code hace el mismo ciclo que un agente: `list_tools` → Claude elige una tool → `call_tool` en
el server → resultado → respuesta. Usa tu suscripción, no créditos de la API.

1. Con el server corriendo, abre una **sesión nueva** de Claude Code en esta carpeta.
2. El archivo `.mcp.json` registra el server `library`: apruébalo cuando lo pida
   (o ejecuta `claude mcp add --transport http library http://127.0.0.1:8000/mcp`).
3. Comprueba que está conectado con `/mcp`.
4. Pregunta: *"¿Qué libros de Borges hay disponibles? Préstale uno a Ana (socio 1)."*

En la terminal del server verás las llamadas de Claude Code junto a las de los otros clients.

### e) Claude Desktop (stdio)
Copia el contenido de `config/claude_desktop_config.example.json` en
`%APPDATA%\Claude\claude_desktop_config.json`, cambia las rutas `D:\\Proyectos\\...` por la carpeta donde
clonaste el repo y reinicia Claude Desktop. Aquí Desktop lanza su
propia copia del server por stdio (no necesita el server HTTP), pero usa la misma `library.db`.

### f) (Opcional, de pago) Agente propio con la API de Claude
> Esto consume créditos de la API de Claude, que se cobran aparte de la suscripción. No es necesario
> para el laboratorio: Claude Code (punto d) cubre el mismo ciclo sin costo extra.

```powershell
ant auth login   # o define ANTHROPIC_API_KEY
.\.venv\Scripts\python.exe clients\agent\agent.py "Recomiéndame un cuento disponible y préstaselo a Sofía (socio 5)"
```
Muestra el ciclo completo que hace cualquier host: `list_tools` → Claude elige una tool →
`call_tool` en el MCP server → `tool_result` de vuelta a Claude. Usa `claude-opus-5-6` y tiene
activado el *fallback* del lado del servidor (si un filtro de seguridad rechaza la petición, la API
la reintenta en otro modelo).

## 6. Qué observar (checklist de validación)

1. Con el server corriendo, conecta Inspector + client Python + client Go **a la vez**.
2. Presta un libro desde uno y consulta `list_loans` o `library://stats` desde otro: el cambio se ve
   en todos, porque comparten server y base.
3. `loans_by_client` en `library://stats` muestra cuántos préstamos hizo cada client.
4. `run_readonly_sql` con `DELETE ...` devuelve `isError: true` (validación + conexión `mode=ro`).
5. `--race` → exactamente un préstamo exitoso.

## 7. Ejercicios para seguir

- Añadir una tool `register_member` y verla aparecer en todos los clients (`notifications/tools/list_changed`).
- Añadir autenticación (OAuth / bearer token) al transporte HTTP; el SDK trae `token_verifier`.
- Cambiar SQLite por PostgreSQL (por ejemplo Supabase) tocando solo `db.py`.
- Reescribir el server en Go con `mcp.NewServer` + `mcp.AddTool` y comprobar que los clients no cambian.
- Usar `ctx.elicit(...)` para que `lend_book` pida confirmación al usuario antes de prestar.
