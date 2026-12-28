"""Agente: un "host" MCP que conecta Claude (Messages API) con el MCP server.

Este es el patrón que usan Claude Desktop, Claude Code, Cursor, etc.:
  1. El host abre un MCP client hacia el server y descubre sus tools (list_tools).
  2. Traduce esas tools al formato de tools de la API de Claude.
  3. Bucle: Claude pide tool_use -> el host llama call_tool en el MCP server -> devuelve tool_result.

Escribimos el bucle a mano a propósito: el objetivo académico es ver el rol del MCP client.

Credenciales:  ant auth login   # o define ANTHROPIC_API_KEY
Uso:           python agent.py "¿Qué libros de Borges hay disponibles? Préstale uno a Ana (socio 1)."
"""

from __future__ import annotations

import argparse
import asyncio
import json

import anthropic
from mcp import Client
from mcp.types import Implementation, TextContent

MODEL = "claude-opus-5-6"
MAX_TURNS = 10


def mcp_tools_to_claude(tools) -> list[dict]:
    """Un tool MCP ya trae JSON Schema en inputSchema: el mapeo es casi directo."""
    return [
        {"name": t.name, "description": t.description or "", "input_schema": t.input_schema}
        for t in tools
    ]


def result_text(result) -> str:
    if result.structured_content is not None:
        return json.dumps(result.structured_content, ensure_ascii=False)
    return "\n".join(c.text for c in result.content if isinstance(c, TextContent))


async def run(question: str, url: str) -> None:
    claude = anthropic.AsyncAnthropic()
    async with Client(url, client_info=Implementation(name="claude-agent", version="1.0")) as mcp:
        tools = mcp_tools_to_claude((await mcp.list_tools()).tools)
        print(f"[host] {len(tools)} tools descubiertas en el MCP server: {[t['name'] for t in tools]}\n")

        messages: list = [{"role": "user", "content": question}]
        for _ in range(MAX_TURNS):
            response = await claude.beta.messages.create(
                model=MODEL,
                max_tokens=16000,
                output_config={"effort": "medium"},
                system=mcp.instructions or "Eres el asistente de una biblioteca.",
                tools=tools,
                messages=messages,
                # Si un clasificador de seguridad rechaza la petición, la API reintenta en otro modelo.
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
            # Se devuelve el contenido completo (incluye bloques de thinking) en cada turno.
            messages.append({"role": "assistant", "content": response.content})

            for block in response.content:
                if block.type == "text" and block.text.strip():
                    print(f"[claude] {block.text}\n")

            if response.stop_reason == "refusal":
                print("[host] Claude rechazó la petición.")
                return
            if response.stop_reason != "tool_use":
                return

            tool_results = []
            for block in response.content:
                if block.type != "tool_use":
                    continue
                print(f"[host -> MCP] call_tool {block.name}({json.dumps(block.input, ensure_ascii=False)})")
                result = await mcp.call_tool(block.name, block.input)
                text = result_text(result)
                print(f"[MCP -> host] {'ERROR ' if result.is_error else ''}{text[:300]}\n")
                tool_results.append(
                    {"type": "tool_result", "tool_use_id": block.id, "content": text, "is_error": bool(result.is_error)}
                )
            # Todos los tool_result de un turno van juntos en un único mensaje de usuario.
            messages.append({"role": "user", "content": tool_results})
        print("[host] Se alcanzó el máximo de turnos.")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("question", nargs="?", default="¿Qué libros de tecnología hay disponibles? Recomiéndame uno.")
    ap.add_argument("--url", default="http://127.0.0.1:8000/mcp")
    args = ap.parse_args()
    asyncio.run(run(args.question, args.url))


if __name__ == "__main__":
    main()
