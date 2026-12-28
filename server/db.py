"""Capa de datos: SQLite puro, sin nada de MCP.

Separarla del server es la idea clave de la arquitectura: el MCP server es solo un
"adaptador" que expone esta lógica de negocio a cualquier MCP client.
"""

from __future__ import annotations

import os
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

HERE = Path(__file__).parent
DB_PATH = Path(os.environ.get("LIBRARY_DB", HERE / "library.db"))
SEED_PATH = HERE / "seed.sql"


def _connect(readonly: bool = False) -> sqlite3.Connection:
    if readonly:
        conn = sqlite3.connect(f"file:{DB_PATH.as_posix()}?mode=ro", uri=True, timeout=10)
    else:
        # isolation_level=None -> controlamos las transacciones a mano (BEGIN IMMEDIATE).
        conn = sqlite3.connect(DB_PATH, timeout=10, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(reset: bool = False) -> None:
    """Crea la base y carga los datos de ejemplo si no existe (o si reset=True)."""
    if reset and DB_PATH.exists():
        DB_PATH.unlink()
    if DB_PATH.exists():
        return
    conn = _connect()
    try:
        conn.executescript(SEED_PATH.read_text(encoding="utf-8"))
        conn.execute("PRAGMA journal_mode = WAL")  # lecturas concurrentes de varios clients
    finally:
        conn.close()


def _rows(cur: sqlite3.Cursor) -> list[dict[str, Any]]:
    return [dict(r) for r in cur.fetchall()]


def search_books(query: str = "", only_available: bool = False) -> list[dict[str, Any]]:
    sql = """
        SELECT b.id, b.title, a.name AS author, b.genre, b.year,
               b.copies_available, b.copies_total
        FROM books b JOIN authors a ON a.id = b.author_id
        WHERE (b.title LIKE :q OR a.name LIKE :q OR b.genre LIKE :q)
    """
    if only_available:
        sql += " AND b.copies_available > 0"
    sql += " ORDER BY b.title"
    with closing(_connect(readonly=True)) as conn:
        return _rows(conn.execute(sql, {"q": f"%{query}%"}))


def get_book(book_id: int) -> dict[str, Any] | None:
    with closing(_connect(readonly=True)) as conn:
        row = conn.execute(
            """SELECT b.*, a.name AS author, a.country AS author_country
               FROM books b JOIN authors a ON a.id = b.author_id WHERE b.id = ?""",
            (book_id,),
        ).fetchone()
        return dict(row) if row else None


class LibraryError(Exception):
    """Error de negocio (se devuelve al client como error de la tool)."""


def lend_book(book_id: int, member_id: int, client_name: str) -> dict[str, Any]:
    """Presta un libro de forma atómica.

    BEGIN IMMEDIATE toma el lock de escritura al inicio: si dos MCP clients intentan
    prestar la última copia al mismo tiempo, el segundo espera y luego ve 0 copias.
    """
    conn = _connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        book = conn.execute("SELECT title, copies_available FROM books WHERE id = ?", (book_id,)).fetchone()
        if book is None:
            raise LibraryError(f"No existe el libro {book_id}")
        if conn.execute("SELECT 1 FROM members WHERE id = ?", (member_id,)).fetchone() is None:
            raise LibraryError(f"No existe el socio {member_id}")
        if book["copies_available"] <= 0:
            raise LibraryError(f"'{book['title']}' no tiene copias disponibles")
        conn.execute("UPDATE books SET copies_available = copies_available - 1 WHERE id = ?", (book_id,))
        cur = conn.execute(
            "INSERT INTO loans (book_id, member_id, client_name) VALUES (?, ?, ?)",
            (book_id, member_id, client_name),
        )
        conn.execute("COMMIT")
        return {"loan_id": cur.lastrowid, "book": book["title"], "copies_left": book["copies_available"] - 1}
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()


def return_book(loan_id: int) -> dict[str, Any]:
    conn = _connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        loan = conn.execute(
            "SELECT book_id, returned_at FROM loans WHERE id = ?", (loan_id,)
        ).fetchone()
        if loan is None:
            raise LibraryError(f"No existe el préstamo {loan_id}")
        if loan["returned_at"] is not None:
            raise LibraryError(f"El préstamo {loan_id} ya fue devuelto")
        conn.execute("UPDATE loans SET returned_at = datetime('now') WHERE id = ?", (loan_id,))
        conn.execute("UPDATE books SET copies_available = copies_available + 1 WHERE id = ?", (loan["book_id"],))
        conn.execute("COMMIT")
        return {"loan_id": loan_id, "status": "returned"}
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()


def list_loans(active_only: bool = True) -> list[dict[str, Any]]:
    sql = """
        SELECT l.id AS loan_id, b.title, m.name AS member, l.client_name,
               l.loaned_at, l.returned_at
        FROM loans l JOIN books b ON b.id = l.book_id JOIN members m ON m.id = l.member_id
    """
    if active_only:
        sql += " WHERE l.returned_at IS NULL"
    sql += " ORDER BY l.id DESC"
    with closing(_connect(readonly=True)) as conn:
        return _rows(conn.execute(sql))


def run_readonly_sql(query: str, limit: int = 50) -> list[dict[str, Any]]:
    """Ejecuta SQL de solo lectura. Doble protección: validación + conexión ?mode=ro."""
    stripped = query.strip().rstrip(";")
    if not stripped.lower().startswith(("select", "with")) or ";" in stripped:
        raise LibraryError("Solo se permite una única sentencia SELECT/WITH")
    with closing(_connect(readonly=True)) as conn:
        cur = conn.execute(stripped)
        return [dict(r) for r in cur.fetchmany(limit)]


def schema() -> str:
    with closing(_connect(readonly=True)) as conn:
        rows = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND sql IS NOT NULL").fetchall()
        return "\n\n".join(r["sql"] + ";" for r in rows)


def stats() -> dict[str, Any]:
    with closing(_connect(readonly=True)) as conn:
        one = lambda q: conn.execute(q).fetchone()[0]  # noqa: E731
        return {
            "books": one("SELECT COUNT(*) FROM books"),
            "copies_total": one("SELECT SUM(copies_total) FROM books"),
            "copies_available": one("SELECT SUM(copies_available) FROM books"),
            "members": one("SELECT COUNT(*) FROM members"),
            "active_loans": one("SELECT COUNT(*) FROM loans WHERE returned_at IS NULL"),
            "loans_by_client": _rows(
                conn.execute("SELECT client_name, COUNT(*) AS loans FROM loans GROUP BY client_name")
            ),
        }
