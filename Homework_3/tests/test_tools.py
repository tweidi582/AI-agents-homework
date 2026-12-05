"""Testy nástrojů, které běží bez API klíče: python -m pytest"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import init_db  # noqa: E402
import mcp_server  # noqa: E402
from mcp.server.mcpserver.exceptions import ToolError  # noqa: E402
from tools import safe_eval  # noqa: E402


@pytest.fixture(autouse=True)
def db(tmp_path, monkeypatch):
    path = init_db.init_db(tmp_path / "test.db")
    monkeypatch.setattr(mcp_server, "DB_PATH", path)


def test_calculator():
    assert safe_eval("(249*2 + 199) * 1,21") == pytest.approx(843.37)
    with pytest.raises(ValueError):
        safe_eval("__import__('os')")


def test_list_tables():
    assert set(mcp_server.list_tables()) == {"zakaznici", "knihy", "objednavky", "polozky_objednavky"}


def test_describe_table_foreign_keys():
    cols = {c["sloupec"]: c for c in mcp_server.describe_table("objednavky")}
    assert cols["zakaznik_id"]["odkazuje_na"] == "zakaznici.id"


def test_run_sql_select():
    res = mcp_server.run_sql("SELECT nazev FROM knihy WHERE skladem_ks = 0")
    assert res["radky"] == [{"nazev": "Nesnesitelná lehkost bytí"}]


def test_run_sql_is_read_only():
    with pytest.raises(ToolError):
        mcp_server.run_sql("DELETE FROM knihy")
    with pytest.raises(ToolError):
        mcp_server.run_sql("WITH x AS (SELECT 1) DELETE FROM knihy")


def test_objednavka_odecte_sklad_a_upozorni():
    res = mcp_server.vytvorit_objednavku(zakaznik_id=2, kniha_id=8, pocet_ks=3)
    assert res["zbyva_skladem"] == 0 and res["upozorneni"]
    assert res["cena_celkem_kc"] == 1647


def test_objednavka_nad_ramec_skladu():
    with pytest.raises(ToolError, match="skladem jen 0"):
        mcp_server.vytvorit_objednavku(zakaznik_id=3, kniha_id=5, pocet_ks=1)
    with pytest.raises(ToolError, match="neexistuje"):
        mcp_server.vytvorit_objednavku(zakaznik_id=99, kniha_id=1, pocet_ks=1)


def test_zruseni_vrati_knihy_na_sklad():
    obj = mcp_server.vytvorit_objednavku(zakaznik_id=1, kniha_id=6, pocet_ks=2)
    res = mcp_server.zmenit_stav_objednavky(obj["cislo_objednavky"], "zrusena")
    assert res["vraceno_na_sklad"] == ["Saturnin: +2 ks"]
    assert mcp_server.run_sql("SELECT skladem_ks FROM knihy WHERE id = 6")["radky"][0]["skladem_ks"] == 9


def test_dorucenou_objednavku_nejde_menit():
    with pytest.raises(ToolError, match="už měnit nejde"):
        mcp_server.zmenit_stav_objednavky(1, "zrusena")


def test_run_sql_error_is_reported():
    with pytest.raises(ToolError, match="no such column"):
        mcp_server.run_sql("SELECT neexistuje FROM knihy")
