"""Nástroje (function tools) definované přímo ve frameworku OpenAI Agents SDK."""
import ast
import datetime as dt
import operator

import httpx
from agents import function_tool

_HEADERS = {"User-Agent": "kurz-ai-agenti-ukol3/1.0 (vzdelavaci projekt)"}

_OPS = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.Div: operator.truediv, ast.Pow: operator.pow, ast.Mod: operator.mod,
    ast.FloorDiv: operator.floordiv, ast.USub: operator.neg, ast.UAdd: operator.pos,
}


def safe_eval(expression: str) -> float:
    """Bezpečně vyhodnotí aritmetický výraz (bez eval)."""
    def _ev(node):
        if isinstance(node, ast.Expression):
            return _ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            return _OPS[type(node.op)](_ev(node.left), _ev(node.right))
        if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
            return _OPS[type(node.op)](_ev(node.operand))
        raise ValueError("Povolená jsou jen čísla a operátory + - * / ** % //")
    return _ev(ast.parse(expression.replace(",", "."), mode="eval"))


@function_tool
def calculator(expression: str) -> str:
    """Přesně spočítá aritmetický výraz, např. '(249*2 + 199) * 1.21'.

    Args:
        expression: Aritmetický výraz s čísly a operátory + - * / ** %.
    """
    try:
        return str(round(safe_eval(expression), 6))
    except Exception as e:  # chybu vrátíme agentovi, ať ji může opravit
        return f"Chyba výpočtu: {e}"


def wikipedia_lookup(query: str, lang: str = "cs") -> str:
    base = f"https://{lang}.wikipedia.org"
    with httpx.Client(headers=_HEADERS, timeout=15) as client:
        hits = client.get(f"{base}/w/api.php", params={
            "action": "query", "list": "search", "srsearch": query,
            "srlimit": 1, "format": "json",
        }).json()["query"]["search"]
        if not hits:
            return f"Na Wikipedii ({lang}) jsem k '{query}' nic nenašel."
        title = hits[0]["title"]
        summary = client.get(f"{base}/api/rest_v1/page/summary/{title.replace(' ', '_')}").json()
    return f"{summary.get('title', title)}: {summary.get('extract', '')}\nZdroj: {base}/wiki/{title.replace(' ', '_')}"


@function_tool
def wikipedia_search(query: str, lang: str = "cs") -> str:
    """Najde článek na Wikipedii a vrátí jeho shrnutí. Použij pro informace, které nejsou v databázi
    (životopis autora, děj knihy, historie).

    Args:
        query: Co hledat, např. 'Karel Čapek'.
        lang: Jazyk Wikipedie, 'cs' nebo 'en'.
    """
    try:
        return wikipedia_lookup(query, lang)
    except Exception as e:
        return f"Wikipedie není dostupná: {e}"


@function_tool
def today() -> str:
    """Vrátí dnešní datum ve formátu YYYY-MM-DD (hodí se pro dotazy typu 'tento měsíc')."""
    return dt.date.today().isoformat()
