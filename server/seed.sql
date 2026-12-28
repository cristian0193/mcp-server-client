-- Esquema y datos de ejemplo de la "Biblioteca MCP".
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS authors (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE,
    country     TEXT
);

CREATE TABLE IF NOT EXISTS books (
    id               INTEGER PRIMARY KEY,
    title            TEXT NOT NULL,
    author_id        INTEGER NOT NULL REFERENCES authors(id),
    genre            TEXT,
    year             INTEGER,
    copies_total     INTEGER NOT NULL CHECK (copies_total >= 0),
    copies_available INTEGER NOT NULL CHECK (copies_available >= 0)
);

CREATE TABLE IF NOT EXISTS members (
    id     INTEGER PRIMARY KEY,
    name   TEXT NOT NULL,
    email  TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS loans (
    id          INTEGER PRIMARY KEY,
    book_id     INTEGER NOT NULL REFERENCES books(id),
    member_id   INTEGER NOT NULL REFERENCES members(id),
    client_name TEXT,                       -- qué MCP client hizo el préstamo
    loaned_at   TEXT NOT NULL DEFAULT (datetime('now')),
    returned_at TEXT
);

INSERT INTO authors (id, name, country) VALUES
 (1, 'Gabriel García Márquez', 'Colombia'),
 (2, 'Isabel Allende', 'Chile'),
 (3, 'Jorge Luis Borges', 'Argentina'),
 (4, 'Julio Cortázar', 'Argentina'),
 (5, 'Mario Vargas Llosa', 'Perú'),
 (6, 'Laura Esquivel', 'México'),
 (7, 'Stuart Russell', 'Reino Unido'),
 (8, 'Martin Kleppmann', 'Alemania');

INSERT INTO books (id, title, author_id, genre, year, copies_total, copies_available) VALUES
 (1,  'Cien años de soledad',                          1, 'Novela',     1967, 3, 3),
 (2,  'El amor en los tiempos del cólera',             1, 'Novela',     1985, 2, 2),
 (3,  'Crónica de una muerte anunciada',               1, 'Novela',     1981, 1, 1),
 (4,  'La casa de los espíritus',                      2, 'Novela',     1982, 2, 2),
 (5,  'Paula',                                         2, 'Memorias',   1994, 1, 1),
 (6,  'Ficciones',                                     3, 'Cuento',     1944, 2, 2),
 (7,  'El Aleph',                                      3, 'Cuento',     1949, 1, 1),
 (8,  'Rayuela',                                       4, 'Novela',     1963, 2, 2),
 (9,  'Bestiario',                                     4, 'Cuento',     1951, 1, 1),
 (10, 'La ciudad y los perros',                        5, 'Novela',     1963, 2, 2),
 (11, 'Conversación en La Catedral',                   5, 'Novela',     1969, 1, 1),
 (12, 'Como agua para chocolate',                      6, 'Novela',     1989, 2, 2),
 (13, 'Artificial Intelligence: A Modern Approach',    7, 'Tecnología', 2020, 3, 3),
 (14, 'Human Compatible',                              7, 'Tecnología', 2019, 1, 1),
 (15, 'Designing Data-Intensive Applications',         8, 'Tecnología', 2017, 2, 2);

INSERT INTO members (id, name, email) VALUES
 (1, 'Ana Torres',     'ana@example.com'),
 (2, 'Luis Pérez',     'luis@example.com'),
 (3, 'María Gómez',    'maria@example.com'),
 (4, 'Carlos Ruiz',    'carlos@example.com'),
 (5, 'Sofía Herrera',  'sofia@example.com');
