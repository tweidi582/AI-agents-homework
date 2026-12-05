"""Vytvoří ukázkovou SQLite databázi knihkupectví (knihkupectvi.db)."""
import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).with_name("knihkupectvi.db")

SCHEMA = """
DROP TABLE IF EXISTS polozky_objednavky;
DROP TABLE IF EXISTS objednavky;
DROP TABLE IF EXISTS knihy;
DROP TABLE IF EXISTS zakaznici;

CREATE TABLE zakaznici (
  id INTEGER PRIMARY KEY,
  jmeno TEXT NOT NULL,
  email TEXT UNIQUE NOT NULL,
  mesto TEXT NOT NULL,
  registrovan TEXT NOT NULL            -- datum YYYY-MM-DD
);
CREATE TABLE knihy (
  id INTEGER PRIMARY KEY,
  nazev TEXT NOT NULL,
  autor TEXT NOT NULL,
  zanr TEXT NOT NULL,
  rok_vydani INTEGER,
  cena_kc REAL NOT NULL,
  skladem_ks INTEGER NOT NULL
);
CREATE TABLE objednavky (
  id INTEGER PRIMARY KEY,
  zakaznik_id INTEGER NOT NULL REFERENCES zakaznici(id),
  datum TEXT NOT NULL,                 -- datum YYYY-MM-DD
  stav TEXT NOT NULL CHECK (stav IN ('nova','zaplacena','odeslana','dorucena','zrusena'))
);
CREATE TABLE polozky_objednavky (
  id INTEGER PRIMARY KEY,
  objednavka_id INTEGER NOT NULL REFERENCES objednavky(id),
  kniha_id INTEGER NOT NULL REFERENCES knihy(id),
  pocet_ks INTEGER NOT NULL,
  cena_za_ks_kc REAL NOT NULL
);
"""

ZAKAZNICI = [
    ("Jana Nováková", "jana.novakova@example.cz", "Praha", "2025-01-14"),
    ("Petr Svoboda", "petr.svoboda@example.cz", "Brno", "2025-03-02"),
    ("Lucie Dvořáková", "lucie.dvorakova@example.cz", "Ostrava", "2025-05-20"),
    ("Martin Černý", "martin.cerny@example.cz", "Praha", "2025-08-11"),
    ("Eva Procházková", "eva.prochazkova@example.cz", "Plzeň", "2026-01-05"),
    ("Tomáš Kučera", "tomas.kucera@example.cz", "Olomouc", "2026-04-18"),
]
KNIHY = [
    ("R.U.R.", "Karel Čapek", "sci-fi", 1920, 249, 12),
    ("Válka s mloky", "Karel Čapek", "sci-fi", 1936, 299, 4),
    ("Osudy dobrého vojáka Švejka", "Jaroslav Hašek", "humor", 1923, 399, 7),
    ("Babička", "Božena Němcová", "klasika", 1855, 199, 15),
    ("Nesnesitelná lehkost bytí", "Milan Kundera", "román", 1984, 349, 0),
    ("Saturnin", "Zdeněk Jirotka", "humor", 1942, 279, 9),
    ("1984", "George Orwell", "dystopie", 1949, 329, 6),
    ("Duna", "Frank Herbert", "sci-fi", 1965, 549, 3),
    ("Malý princ", "Antoine de Saint-Exupéry", "pohádka", 1943, 229, 20),
    ("Proces", "Franz Kafka", "román", 1925, 289, 2),
]
OBJEDNAVKY = [
    (1, "2026-09-03", "dorucena"), (2, "2026-09-15", "dorucena"),
    (1, "2026-10-01", "dorucena"), (3, "2026-10-12", "odeslana"),
    (4, "2026-10-28", "zrusena"), (5, "2026-11-05", "zaplacena"),
    (2, "2026-11-17", "dorucena"), (6, "2026-11-25", "nova"),
    (4, "2026-12-01", "zaplacena"), (3, "2026-12-03", "nova"),
]
POLOZKY = [
    (1, 1, 1, 249), (1, 4, 2, 199), (2, 8, 1, 549), (2, 7, 1, 329),
    (3, 3, 1, 399), (4, 9, 3, 229), (4, 6, 1, 279), (5, 5, 1, 349),
    (6, 2, 1, 299), (6, 10, 1, 289), (7, 8, 1, 549), (7, 1, 2, 249),
    (8, 7, 1, 329), (9, 6, 2, 279), (9, 9, 1, 229), (10, 3, 1, 399),
    (10, 4, 1, 199),
]


def init_db(path: Path = DB_PATH) -> Path:
    with sqlite3.connect(path) as con:
        con.executescript(SCHEMA)
        con.executemany("INSERT INTO zakaznici (jmeno, email, mesto, registrovan) VALUES (?,?,?,?)", ZAKAZNICI)
        con.executemany("INSERT INTO knihy (nazev, autor, zanr, rok_vydani, cena_kc, skladem_ks) VALUES (?,?,?,?,?,?)", KNIHY)
        con.executemany("INSERT INTO objednavky (zakaznik_id, datum, stav) VALUES (?,?,?)", OBJEDNAVKY)
        con.executemany("INSERT INTO polozky_objednavky (objednavka_id, kniha_id, pocet_ks, cena_za_ks_kc) VALUES (?,?,?,?)", POLOZKY)
    return path


if __name__ == "__main__":
    print(f"Databáze vytvořena: {init_db()}")
