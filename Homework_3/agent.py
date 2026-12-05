"""Úkol 3: Asistent knihkupectví, ReAct agent s nástroji (OpenAI Agents SDK + MCP).

Spuštění:
    python init_db.py                                # jednou, vytvoří databázi
    python agent.py                                  # chat v terminálu
    python agent.py "Které knihy nejsou skladem?"    # jedna otázka
"""
import asyncio
import json
import os
import sqlite3
import sys
from pathlib import Path
from typing import Callable

from dotenv import load_dotenv
from agents import Agent, Runner
from agents.mcp import MCPServerStdio

from tools import calculator, today, wikipedia_search

load_dotenv()
HERE = Path(__file__).parent
DB_PATH = HERE / "knihkupectvi.db"
MODEL = os.getenv("OPENAI_MODEL", "gpt-4.1-mini")
MAX_TURNS = 15

# Nástroje, které mění data. Než se spustí, aplikace se zeptá uživatele.
ZAPISOVE_NASTROJE = ["vytvorit_objednavku", "zmenit_stav_objednavky"]

INSTRUCTIONS = """Jsi asistent malého knihkupectví. Pomáháš personálu s dotazy na knihy, sklad, zákazníky,
objednávky a tržby. Mluvíš česky, přirozeně a stručně, jako ochotný kolega za pultem.

Postupuješ krok za krokem: rozmysli si, co potřebuješ zjistit, zavolej vhodný nástroj,
podívej se na výsledek a pokračuj, dokud nemáš dost informací na odpověď.

Nástroje:
- Databáze (MCP server): list_tables, describe_table a run_sql na čtení (SQLite, jen SELECT).
  Tabulky a hlavní sloupce:
    zakaznici (id, jmeno, email, mesto, registrovan)  -- jmeno je celé jméno, např. 'Jana Nováková'
    knihy (id, nazev, autor, zanr, rok_vydani, cena_kc, skladem_ks)
    objednavky (id, zakaznik_id, datum, stav)  -- stav: nova, zaplacena, odeslana, dorucena, zrusena
    polozky_objednavky (id, objednavka_id, kniha_id, pocet_ks, cena_za_ks_kc)
  Když si nejsi jistý, zavolej describe_table.
- vytvorit_objednavku a zmenit_stav_objednavky na zápis.
- wikipedia_search na informace mimo databázi, třeba o autorech. Uveď, že je máš z Wikipedie.
- calculator na každý výpočet (součty, průměry, procenta, DPH 21 %).
- today, když potřebuješ dnešní datum.

Pravidla:
1. Čísla, ceny, stav skladu ani jména si nikdy nevymýšlej, vždy je ověř v databázi.
2. Tržby počítej jako součet pocet_ks * cena_za_ks_kc a zrušené objednávky do nich nezahrnuj,
   pokud uživatel nechce jinak.
3. Když dotaz skončí chybou, přečti si hlášku, oprav ho a zkus to znovu.
   Lidi a knihy hledej volně, protože uživatel může napsat jen část jména nebo jiný pád:
   např. WHERE jmeno LIKE '%Novák%' nebo WHERE nazev LIKE '%Saturnin%'. Když nic nenajdeš,
   zkus kratší část jména, a teprve pak řekni, že záznam neexistuje. Když najdeš víc shod, zeptej se, kterou myslí.
4. Před zápisem si v databázi najdi správné ID zákazníka, knihy nebo objednávky. Pak zápisový nástroj hned zavolej
   a v chatu se na potvrzení NEPTEJ. Aplikace sama ukáže uživateli shrnutí a nechá ho akci schválit v terminálu,
   další otázka by byla zbytečná. Když uživatel zápis zamítne, nic dalšího nezkoušej
   a jen to potvrď.
5. Objednávka obsahuje vždy jednu knihu. Víc různých titulů = víc objednávek.
6. Když nástroj vrátí upozornění, že dochází zásoba, řekni to a navrhni doobjednání.
7. Ceny piš v Kč s mezerou mezi tisíci (1 925 Kč). Delší výpisy dávej do přehledného seznamu."""


def create_db_server() -> MCPServerStdio:
    return MCPServerStdio(
        name="knihkupectvi-db",
        params={"command": sys.executable, "args": [str(HERE / "mcp_server.py")]},
        cache_tools_list=True,
        client_session_timeout_seconds=30,
        require_approval={name: "always" for name in ZAPISOVE_NASTROJE},
    )


def build_agent(db_server: MCPServerStdio, model=MODEL) -> Agent:
    return Agent(
        name="Asistent knihkupectví",
        instructions=INSTRUCTIONS,
        model=model,
        tools=[wikipedia_search, calculator, today],
        mcp_servers=[db_server],
    )


# ---------- výpis kroků a potvrzování ----------

def _as_text(output) -> str:
    if isinstance(output, dict) and "text" in output:
        output = output["text"]
    elif isinstance(output, list):
        output = " ".join(_as_text(o) for o in output)
    return " ".join(str(output).split())


def print_trace(result, shown: set) -> None:
    """Vypíše, jaké nástroje agent volal a co dostal zpátky (je tak vidět smyčka ReAct)."""
    for item in result.new_items:
        if item.type not in ("tool_call_item", "tool_call_output_item"):
            continue
        key = (item.type, getattr(item.raw_item, "call_id", None) or (item.raw_item.get("call_id") if isinstance(item.raw_item, dict) else id(item)))
        if key in shown:  # po potvrzení SDK vrací i dřívější kroky, ty už znovu nevypisujeme
            continue
        shown.add(key)
        if item.type == "tool_call_item":
            raw = item.raw_item
            print(f"  🔧 {getattr(raw, 'name', 'nástroj')}({getattr(raw, 'arguments', '')})")
        else:
            out = _as_text(item.output)
            print(f"  👀 {out[:200]}{'…' if len(out) > 200 else ''}")


def describe_action(tool_name: str, args: dict) -> str:
    """Převede volání zápisového nástroje na srozumitelnou větu s názvy z databáze."""
    try:
        con = sqlite3.connect(f"file:{DB_PATH.as_posix()}?mode=ro", uri=True)
        if tool_name == "vytvorit_objednavku":
            z = con.execute("SELECT jmeno FROM zakaznici WHERE id = ?", (args.get("zakaznik_id"),)).fetchone()
            k = con.execute("SELECT nazev, cena_kc FROM knihy WHERE id = ?", (args.get("kniha_id"),)).fetchone()
            ks = args.get("pocet_ks", 0)
            if z and k:
                cena = f"{ks * k[1]:,.0f}".replace(",", " ")
                return f"Nová objednávka: {ks}× {k[0]} pro {z[0]}, celkem {cena} Kč"
        if tool_name == "zmenit_stav_objednavky":
            o = con.execute("SELECT stav FROM objednavky WHERE id = ?", (args.get("objednavka_id"),)).fetchone()
            if o:
                return f"Objednávka {args['objednavka_id']}: změna stavu z '{o[0]}' na '{args.get('novy_stav')}'"
    except sqlite3.Error:
        pass
    return f"{tool_name}({json.dumps(args, ensure_ascii=False)})"


def ask_in_terminal(text: str) -> bool:
    answer = input(f"  ⚠️  {text}. Provést? (a/n) ").strip().lower()
    return answer in {"a", "ano", "y", "yes"}


async def ask(agent: Agent, history: list, question: str, confirm: Callable[[str], bool] = ask_in_terminal):
    """Jedno kolo konverzace. Když agent chce zapisovat, zastaví se a počká na potvrzení."""
    shown: set = set()
    result = await Runner.run(agent, history + [{"role": "user", "content": question}], max_turns=MAX_TURNS)
    print_trace(result, shown)
    while result.interruptions:
        state = result.to_state()
        for item in result.interruptions:
            args = json.loads(item.arguments or "{}")
            if confirm(describe_action(item.tool_name, args)):
                state.approve(item)
            else:
                state.reject(item, rejection_message="Uživatel tuhle akci zamítl, nic se nezapsalo.")
        result = await Runner.run(agent, state, max_turns=MAX_TURNS)
        print_trace(result, shown)
    return result


async def main() -> None:
    if not os.getenv("OPENAI_API_KEY"):
        sys.exit("Chybí OPENAI_API_KEY. Zkopíruj .env.example na .env a vlož do něj svůj klíč.")
    if not DB_PATH.exists():
        sys.exit("Chybí databáze. Spusť nejdřív: python init_db.py")

    async with create_db_server() as db_server:
        agent = build_agent(db_server)

        if len(sys.argv) > 1:  # jedna otázka z příkazové řádky
            result = await ask(agent, [], " ".join(sys.argv[1:]))
            print(f"\n🤖 {result.final_output}")
            return

        print("📚 Asistent knihkupectví. Ptej se na knihy, sklad, zákazníky nebo objednávky.")
        print("   Chat ukončíš slovem 'konec'.\n")
        history: list = []
        while True:
            try:
                question = input("🧑 ").strip()
            except (EOFError, KeyboardInterrupt):
                break
            if question.lower() in {"konec", "exit", "quit"}:
                break
            if not question:
                continue
            result = await ask(agent, history, question)
            print(f"🤖 {result.final_output}\n")
            history = result.to_input_list()  # paměť konverzace


if __name__ == "__main__":
    asyncio.run(main())
