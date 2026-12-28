"""MCP client en Python (SDK oficial mcp 2.x) contra el server por Streamable HTTP.

Uso:
  python client.py                 # demo: descubre tools/resources/prompts y las usa
  python client.py --race          # prueba de concurrencia: 2 clients piden la última copia a la vez
  python client.py --url http://127.0.0.1:8000/mcp --name mi-client
"""

from __future__ import annotations

import argparse
import asyncio
import json

from mcp import Client
from mcp.types import Implementation, TextContent

DEFAULT_URL = "http://127.0.0.1:8000/mcp"


def show(result) -> str:
    """Convierte un CallToolResult en texto legible."""
    if result.structured_content is not None:
        return json.dumps(result.structured_content, ensure_ascii=False, indent=2)
    return "\n".join(c.text for c in result.content if isinstance(c, TextContent))


async def demo(url: str, name: str) -> None:
    async with Client(url, client_info=Implementation(name=name, version="1.0")) as client:
        info = client.server_info
        print(f"Conectado a {info.name if info else '?'} (protocolo {client.protocol_version})\n")

        print("== Tools ==")
        for t in (await client.list_tools()).tools:
            print(f"  - {t.name}: {t.description.splitlines()[0] if t.description else ''}")

        print("\n== Resources ==")
        for r in (await client.list_resources()).resources:
            print(f"  - {r.uri}  ({r.mime_type})")

        print("\n== Prompts ==")
        for p in (await client.list_prompts()).prompts:
            print(f"  - {p.name}: {[a.name for a in p.arguments or []]}")

        print("\n== call_tool search_books(query='Tecnología', only_available=True) ==")
        print(show(await client.call_tool("search_books", {"query": "Tecnología", "only_available": True})))

        print("\n== call_tool lend_book(book_id=13, member_id=2) ==")
        lend = await client.call_tool("lend_book", {"book_id": 13, "member_id": 2})
        print(("ERROR: " if lend.is_error else "") + show(lend))

        print("\n== call_tool run_readonly_sql ==")
        sql = "SELECT genre, COUNT(*) AS n FROM books GROUP BY genre ORDER BY n DESC"
        print(show(await client.call_tool("run_readonly_sql", {"query": sql})))

        print("\n== call_tool run_readonly_sql con DELETE (debe fallar) ==")
        bad = await client.call_tool("run_readonly_sql", {"query": "DELETE FROM books"})
        print(("ERROR: " if bad.is_error else "") + show(bad))

        print("\n== read_resource library://stats ==")
        stats = await client.read_resource("library://stats")
        print(stats.contents[0].text)

        print("\n== get_prompt recommend_books ==")
        prompt = await client.get_prompt("recommend_books", {"genre": "Cuento", "mood": "misterioso"})
        print(prompt.messages[0].content.text)


async def race(url: str) -> None:
    """Dos clients independientes intentan prestar 'El Aleph' (1 copia) al mismo tiempo."""

    async def one(name: str, member_id: int):
        async with Client(url, client_info=Implementation(name=name, version="1.0")) as c:
            r = await c.call_tool("lend_book", {"book_id": 7, "member_id": member_id})
            return name, r

    results = await asyncio.gather(one("racer-A", 3), one("racer-B", 4))
    for name, r in results:
        print(f"{name}: {'ERROR - ' if r.is_error else 'OK - '}{show(r)}")
    ok = sum(not r.is_error for _, r in results)
    print(f"\nPréstamos exitosos: {ok} (esperado: 1 si quedaba una copia, 0 si ya estaba prestado)")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default=DEFAULT_URL)
    ap.add_argument("--name", default="python-cli")
    ap.add_argument("--race", action="store_true")
    args = ap.parse_args()
    asyncio.run(race(args.url) if args.race else demo(args.url, args.name))


if __name__ == "__main__":
    main()
