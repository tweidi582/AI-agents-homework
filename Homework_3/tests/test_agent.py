"""Test celé smyčky agenta bez API klíče: místo OpenAI hraje model předem daný scénář (ScriptedModel).
Ověřuje, že agent volá MCP nástroje a že zápis proběhne jen po potvrzení uživatelem."""
import asyncio
import sqlite3
import sys
from pathlib import Path

import pytest
from agents import set_tracing_disabled
from agents.testing import ScriptedModel, assistant_message, function_call

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import agent as app  # noqa: E402
import init_db  # noqa: E402

set_tracing_disabled(True)  # testy nic neposílají do OpenAI


@pytest.fixture(autouse=True)
def fresh_db():
    init_db.init_db(app.DB_PATH)
    yield
    init_db.init_db(app.DB_PATH)


def skladem(kniha_id: int) -> int:
    with sqlite3.connect(app.DB_PATH) as con:
        return con.execute("SELECT skladem_ks FROM knihy WHERE id = ?", (kniha_id,)).fetchone()[0]


def run_scenario(steps, confirm):
    async def go():
        model = ScriptedModel(steps)
        async with app.create_db_server() as server:
            result = await app.ask(app.build_agent(server, model=model), [], "test", confirm=confirm)
        model.assert_complete()
        return result
    return asyncio.run(go())


def test_cteni_pres_mcp():
    result = run_scenario([
        [function_call("run_sql", {"query": "SELECT nazev FROM knihy WHERE skladem_ks = 0"}, call_id="c1")],
        [assistant_message("Není skladem: Nesnesitelná lehkost bytí.")],
    ], confirm=lambda _: pytest.fail("čtení nemá vyžadovat potvrzení"))
    outputs = [str(i.output) for i in result.new_items if i.type == "tool_call_output_item"]
    assert "Nesnesitelná lehkost bytí" in outputs[0]


def test_objednavka_po_potvrzeni():
    otazky = []
    run_scenario([
        [function_call("vytvorit_objednavku", {"zakaznik_id": 1, "kniha_id": 6, "pocet_ks": 2}, call_id="c1")],
        [assistant_message("Objednávka je založená.")],
    ], confirm=lambda text: otazky.append(text) or True)
    assert otazky == ["Nová objednávka: 2× Saturnin pro Jana Nováková, celkem 558 Kč"]
    assert skladem(6) == 7


def test_zamitnuta_objednavka_nic_nezapise():
    run_scenario([
        [function_call("vytvorit_objednavku", {"zakaznik_id": 1, "kniha_id": 6, "pocet_ks": 2}, call_id="c1")],
        [assistant_message("Dobře, objednávku nezakládám.")],
    ], confirm=lambda _: False)
    assert skladem(6) == 9
