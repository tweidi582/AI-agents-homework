"""MCP server s nástroji pro databázi knihkupectví.

Agent se k němu připojuje přes stdio (viz agent.py). Stejný server ale jde
připojit i do Claude Desktop, Cursoru nebo jiného frameworku, protože nástroje
nejsou svázané s OpenAI Agents SDK.

Nástroje:
- list_tables, describe_table, run_sql: čtení (databáze otevřená jen pro čtení)
- vytvorit_objednavku, zmenit_stav_objednavky: zápis přes připravené dotazy s kontrolami
"""
import sqlite3
from datetime import date
from pathlib import Path

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

DB_PATH = Path(__file__).with_name("knihkupectvi.db")
MAX_ROWS = 50
STAVY = ("nova", "zaplacena", "odeslana", "dorucena", "zrusena")
KONECNE_STAVY = ("dorucena", "zrusena")
MALO_SKLADEM = 3

mcp = MCPServer("knihkupectvi-db", log_level="ERROR")


def _connect(read_only: bool = True) -> sqlite3.Connection:
    if not DB_PATH.exists():
        raise ToolError("Databáze neexistuje. Spusť nejdřív: python init_db.py")
    mode = "ro" if read_only else "rw"
    con = sqlite3.connect(f"file:{DB_PATH.as_posix()}?mode={mode}", uri=True)
    con.row_factory = sqlite3.Row
    return con


# ---------- čtení ----------

@mcp.tool()
def list_tables() -> list[str]:
    """Vrátí seznam tabulek v databázi knihkupectví."""
    with _connect() as con:
        rows = con.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall()
    return [r["name"] for r in rows]


@mcp.tool()
def describe_table(table: str) -> list[dict]:
    """Vrátí sloupce tabulky (název, typ a na co odkazují cizí klíče). Hodí se před psaním SQL dotazu."""
    with _connect() as con:
        if table not in [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")]:
            raise ToolError(f"Tabulka '{table}' neexistuje.")
        cols = [{"sloupec": r["name"], "typ": r["type"]} for r in con.execute(f"PRAGMA table_info('{table}')")]
        for fk in con.execute(f"PRAGMA foreign_key_list('{table}')"):
            for c in cols:
                if c["sloupec"] == fk["from"]:
                    c["odkazuje_na"] = f"{fk['table']}.{fk['to']}"
    return cols


@mcp.tool()
def run_sql(query: str) -> dict:
    """Spustí jeden SQL dotaz SELECT (SQLite) a vrátí nalezené řádky, nejvýš 50. Zapisovat tudy nejde."""
    q = query.strip().rstrip(";")
    if not q.lower().startswith(("select", "with")):
        raise ToolError("Tímhle nástrojem jde jen číst (SELECT). Na zápis použij vytvorit_objednavku nebo zmenit_stav_objednavky.")
    try:
        with _connect() as con:
            rows = [dict(r) for r in con.execute(q).fetchmany(MAX_ROWS + 1)]
    except sqlite3.Error as e:  # chybu vrátíme agentovi, ať dotaz opraví
        raise ToolError(f"Chyba SQL: {e}") from e
    return {"pocet_radku": min(len(rows), MAX_ROWS), "zkraceno": len(rows) > MAX_ROWS, "radky": rows[:MAX_ROWS]}


# ---------- zápis ----------

@mcp.tool()
def vytvorit_objednavku(zakaznik_id: int, kniha_id: int, pocet_ks: int) -> dict:
    """Založí novou objednávku jedné knihy pro existujícího zákazníka a odečte kusy ze skladu.
    Vrátí číslo objednávky, cenu a kolik kusů zbylo skladem."""
    if pocet_ks < 1:
        raise ToolError("Počet kusů musí být aspoň 1.")
    con = _connect(read_only=False)
    try:
        with con:  # jedna transakce: buď projde všechno, nebo nic
            zakaznik = con.execute("SELECT jmeno FROM zakaznici WHERE id = ?", (zakaznik_id,)).fetchone()
            if zakaznik is None:
                raise ToolError(f"Zákazník s ID {zakaznik_id} neexistuje.")
            kniha = con.execute("SELECT nazev, cena_kc, skladem_ks FROM knihy WHERE id = ?", (kniha_id,)).fetchone()
            if kniha is None:
                raise ToolError(f"Kniha s ID {kniha_id} neexistuje.")
            if kniha["skladem_ks"] < pocet_ks:
                raise ToolError(f"„{kniha['nazev']}“ je skladem jen {kniha['skladem_ks']} ks.")
            cur = con.execute(
                "INSERT INTO objednavky (zakaznik_id, datum, stav) VALUES (?, ?, 'nova')",
                (zakaznik_id, date.today().isoformat()),
            )
            objednavka_id = cur.lastrowid
            con.execute(
                "INSERT INTO polozky_objednavky (objednavka_id, kniha_id, pocet_ks, cena_za_ks_kc) VALUES (?, ?, ?, ?)",
                (objednavka_id, kniha_id, pocet_ks, kniha["cena_kc"]),
            )
            con.execute("UPDATE knihy SET skladem_ks = skladem_ks - ? WHERE id = ?", (pocet_ks, kniha_id))
    finally:
        con.close()
    zbyva = kniha["skladem_ks"] - pocet_ks
    return {
        "cislo_objednavky": objednavka_id,
        "zakaznik": zakaznik["jmeno"],
        "kniha": kniha["nazev"],
        "pocet_ks": pocet_ks,
        "cena_celkem_kc": pocet_ks * kniha["cena_kc"],
        "zbyva_skladem": zbyva,
        "upozorneni": f"Dochází zásoba, zbývá jen {zbyva} ks." if zbyva < MALO_SKLADEM else None,
    }


@mcp.tool()
def zmenit_stav_objednavky(objednavka_id: int, novy_stav: str) -> dict:
    """Změní stav objednávky na zaplacena, odeslana, dorucena nebo zrusena.
    Při zrušení vrátí knihy zpátky na sklad. Doručené a zrušené objednávky už měnit nejde."""
    if novy_stav not in STAVY:
        raise ToolError(f"Neznámý stav '{novy_stav}'. Povolené: {', '.join(STAVY)}.")
    con = _connect(read_only=False)
    try:
        with con:
            obj = con.execute("SELECT stav FROM objednavky WHERE id = ?", (objednavka_id,)).fetchone()
            if obj is None:
                raise ToolError(f"Objednávka {objednavka_id} neexistuje.")
            if obj["stav"] in KONECNE_STAVY:
                raise ToolError(f"Objednávka {objednavka_id} je ve stavu '{obj['stav']}', ten už měnit nejde.")
            con.execute("UPDATE objednavky SET stav = ? WHERE id = ?", (novy_stav, objednavka_id))
            vraceno = []
            if novy_stav == "zrusena":
                polozky = con.execute(
                    "SELECT p.kniha_id, p.pocet_ks, k.nazev FROM polozky_objednavky p "
                    "JOIN knihy k ON k.id = p.kniha_id WHERE p.objednavka_id = ?", (objednavka_id,)
                ).fetchall()
                for p in polozky:
                    con.execute("UPDATE knihy SET skladem_ks = skladem_ks + ? WHERE id = ?", (p["pocet_ks"], p["kniha_id"]))
                    vraceno.append(f"{p['nazev']}: +{p['pocet_ks']} ks")
    finally:
        con.close()
    return {"objednavka": objednavka_id, "puvodni_stav": obj["stav"], "novy_stav": novy_stav, "vraceno_na_sklad": vraceno}


if __name__ == "__main__":
    mcp.run()  # stdio transport
