"""MCP Server "Biblioteca" con el SDK oficial de Python (mcp 2.x).

En mcp 2.x, FastMCP pasó a llamarse MCPServer. Expone las tres primitivas de MCP:
  * Tools     -> acciones que el modelo puede invocar (buscar, prestar, devolver, SQL)
  * Resources -> datos de solo lectura que el client puede leer (esquema, estadísticas)
  * Prompts   -> plantillas reutilizables que el usuario elige (recomendar libros)

Uso:
  python library_server.py                    # Streamable HTTP en http://127.0.0.1:8000/mcp
  python library_server.py --transport stdio  # stdio (Claude Desktop lo lanza como subproceso)
  python library_server.py --reset            # recrea library.db con los datos de ejemplo
"""

from __future__ import annotations

import argparse
import json
import logging
import sqlite3
import sys
from typing import Any

from contextlib import contextmanager

from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

import db

# Los logs van a stderr: en stdio, stdout está reservado para los mensajes JSON-RPC.
sys.stderr.reconfigure(encoding="utf-8")  # acentos correctos en la consola de Windows
logging.basicConfig(stream=sys.stderr, level=logging.INFO, format="%(asctime)s [library] %(message)s")
log = logging.getLogger("library")

mcp = MCPServer(
    name="library",
    title="Biblioteca MCP",
    version="1.0.0",
    instructions=(
        "Servidor de una biblioteca. Usa search_books para encontrar libros, lend_book/return_book "
        "para préstamos y el resource library://schema antes de escribir SQL con run_readonly_sql."
    ),
)


def client_name(ctx: Context | None) -> str:
    """Identifica qué MCP client hace la llamada (solo informativo, no es autenticación)."""
    try:
        params = ctx.session.client_params if ctx else None
        if params and params.client_info:
            return f"{params.client_info.name}/{params.client_info.version}"
    except Exception:  # noqa: BLE001
        pass
    if ctx and ctx.headers and "user-agent" in ctx.headers:
        return ctx.headers["user-agent"]
    return "desconocido"


def audit(ctx: Context | None, tool: str, args: dict[str, Any]) -> str:
    who = client_name(ctx)
    log.info("client=%-28s tool=%-16s args=%s", who, tool, json.dumps(args, ensure_ascii=False))
    return who


@contextmanager
def business_errors():
    """Convierte errores de negocio en ToolError: el client recibe isError=true con el mensaje.
    (Cualquier otra excepción se oculta al client y solo queda en el log del server.)"""
    try:
        yield
    except (db.LibraryError, sqlite3.Error) as exc:
        raise ToolError(str(exc)) from exc


# ----------------------------------------------------------------------------- Tools
READ_ONLY = ToolAnnotations(readOnlyHint=True, openWorldHint=False)


@mcp.tool(annotations=READ_ONLY)
def search_books(ctx: Context, query: str = "", only_available: bool = False) -> list[dict[str, Any]]:
    """Busca libros por título, autor o género. Cadena vacía = todos los libros."""
    audit(ctx, "search_books", {"query": query, "only_available": only_available})
    return db.search_books(query, only_available)


@mcp.tool(annotations=READ_ONLY)
def get_book(ctx: Context, book_id: int) -> dict[str, Any]:
    """Devuelve el detalle de un libro por su id."""
    audit(ctx, "get_book", {"book_id": book_id})
    book = db.get_book(book_id)
    if book is None:
        raise ToolError(f"No existe el libro {book_id}")
    return book


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False))
def lend_book(ctx: Context, book_id: int, member_id: int) -> dict[str, Any]:
    """Presta un libro a un socio (ids 1-5). Falla si no quedan copias disponibles."""
    who = audit(ctx, "lend_book", {"book_id": book_id, "member_id": member_id})
    with business_errors():
        return db.lend_book(book_id, member_id, who)


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False))
def return_book(ctx: Context, loan_id: int) -> dict[str, Any]:
    """Registra la devolución de un préstamo."""
    audit(ctx, "return_book", {"loan_id": loan_id})
    with business_errors():
        return db.return_book(loan_id)


@mcp.tool(annotations=READ_ONLY)
def list_loans(ctx: Context, active_only: bool = True) -> list[dict[str, Any]]:
    """Lista los préstamos (por defecto solo los activos) e indica qué MCP client los hizo."""
    audit(ctx, "list_loans", {"active_only": active_only})
    return db.list_loans(active_only)


@mcp.tool(annotations=READ_ONLY)
def run_readonly_sql(ctx: Context, query: str, limit: int = 50) -> list[dict[str, Any]]:
    """Ejecuta una única sentencia SELECT sobre la base de la biblioteca (máx. `limit` filas).
    Lee primero el resource library://schema para conocer las tablas."""
    audit(ctx, "run_readonly_sql", {"query": query, "limit": limit})
    with business_errors():
        return db.run_readonly_sql(query, limit)


# ------------------------------------------------------------------------- Resources
@mcp.resource("library://schema", mime_type="text/plain", description="DDL de las tablas SQLite")
def schema_resource() -> str:
    return db.schema()


@mcp.resource("library://stats", mime_type="application/json", description="Estadísticas en vivo")
def stats_resource() -> str:
    return json.dumps(db.stats(), ensure_ascii=False, indent=2)


@mcp.resource("library://books/{book_id}", mime_type="application/json", description="Ficha de un libro")
def book_resource(book_id: str) -> str:
    return json.dumps(db.get_book(int(book_id)), ensure_ascii=False, indent=2)


# --------------------------------------------------------------------------- Prompts
@mcp.prompt(title="Recomendar libros")
def recommend_books(genre: str, mood: str = "cualquiera") -> str:
    """Plantilla para que el modelo recomiende libros disponibles de un género."""
    return (
        f"Quiero leer algo del género '{genre}' con un tono '{mood}'. "
        "Usa la tool search_books con only_available=true, elige como máximo 3 libros "
        "y explica en una frase por qué cada uno encaja."
    )


# ------------------------------------------------------------------------------ Main
def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--transport", choices=["http", "stdio"], default="http")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--reset", action="store_true", help="recrea la base con los datos de ejemplo")
    args = parser.parse_args()

    db.init_db(reset=args.reset)
    log.info("DB en %s", db.DB_PATH)

    if args.transport == "stdio":
        mcp.run("stdio")
    else:
        log.info("Escuchando en http://%s:%d/mcp", args.host, args.port)
        mcp.run("streamable-http", host=args.host, port=args.port)


if __name__ == "__main__":
    main()
