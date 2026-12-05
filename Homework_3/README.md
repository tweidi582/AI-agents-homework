# Asistent knihkupectví: AI agent s nástroji

Úkol 3 z kurzu AI agenti. Agent v Pythonu postavený na **OpenAI Agents SDK**, který pomáhá personálu
malého knihkupectví. V terminálu se ho dá normálně česky zeptat třeba „Co nám dochází na skladě?“
nebo „Kolik jsme utržili v listopadu?“ a on si odpověď sám dohledá. Umí taky založit objednávku
nebo změnit její stav, ale jen když to v terminálu potvrdíš.

## Jak funguje

Agent pracuje ve smyčce **ReAct** (Reason + Act): model si rozmyslí, co potřebuje zjistit, zavolá
nástroj, podívá se na výsledek a pokračuje, dokud nemá odpověď. V terminálu je každý krok vidět:
🔧 je volání nástroje, 👀 je to, co nástroj vrátil.

```
uživatel ──► agent.py (Agent + Runner, smyčka ReAct, potvrzování zápisů)
               │  model OpenAI (výchozí gpt-4.1-mini)
               ├── MCP (stdio) ──► mcp_server.py ──► knihkupectvi.db (SQLite)
               └── nástroje ve frameworku: wikipedia_search, calculator, today
```

### Nástroje

| Nástroj | Kde žije | Co dělá |
|---|---|---|
| `list_tables`, `describe_table`, `run_sql` | MCP server | Čtení z databáze. Spojení je otevřené jen pro čtení, takže tudy nejde nic změnit. |
| `vytvorit_objednavku` | MCP server | Založí objednávku, odečte kusy ze skladu, při nedostatku kusů odmítne. Pod 3 kusy vrátí upozornění. |
| `zmenit_stav_objednavky` | MCP server | Posune stav objednávky. Při zrušení vrátí knihy na sklad, doručené a zrušené už měnit nejde. |
| `wikipedia_search` | function tool | Informace, které v databázi nejsou, třeba o autorech. |
| `calculator` | function tool | Přesné výpočty bez `eval` (bezpečný parser výrazů). |
| `today` | function tool | Dnešní datum pro dotazy typu „tento měsíc“. |

### Proč zrovna takhle

- **Databáze přes MCP.** Zadání doporučuje MCP místo nástrojů svázaných s frameworkem. `mcp_server.py`
  je samostatný server, takže ho jde beze změny připojit i do Claude Desktop, Cursoru nebo jiného
  frameworku. Wikipedie a kalkulačka jsou naopak udělané jako nástroje přímo v Agents SDK, aby byl vidět
  rozdíl mezi oběma přístupy.
- **Potvrzení zápisu je v kódu, ne jen v promptu.** Zápisové nástroje mají v MCP serveru nastavené
  `require_approval`. Když je agent chce použít, SDK běh zastaví, aplikace ukáže srozumitelné shrnutí
  („Nová objednávka: 2× Saturnin pro Jana Nováková, celkem 558 Kč. Provést? (a/n)“) a pokračuje,
  až když odpovíš. Agent to nemůže obejít, ani kdyby se spletl.
- **Kontroly přímo v nástrojích.** Neexistující zákazník, málo kusů nebo změna doručené objednávky skončí
  srozumitelnou chybou, kterou agent přečte a vysvětlí. Zápis běží v jedné transakci, takže se nikdy
  nezapíše jen půlka objednávky.
- **Agent si nevymýšlí.** V instrukcích má, že čísla a jména musí vždycky ověřit v databázi
  a že výpočty dělá kalkulačkou.
- **Paměť konverzace.** Historie se předává do dalšího dotazu, takže se dá navazovat („a bez DPH?“).

## Spuštění

Potřebuješ Python 3.10 nebo novější a API klíč OpenAI.

```bash
python -m venv .venv
.venv\Scripts\activate             # Windows (na macOS/Linuxu: source .venv/bin/activate)
pip install -r requirements.txt
copy .env.example .env             # na macOS/Linuxu: cp .env.example .env, pak do .env vlož klíč
python init_db.py                  # vytvoří knihkupectvi.db s ukázkovými daty
python agent.py                    # chat v terminálu
python agent.py "Které knihy nejsou skladem?"   # jedna otázka
```

### Testy

```bash
python -m pytest
```

Testy běží bez API klíče. Kontrolují nástroje (čtení, objednávky, sklad, chybové stavy) i celou smyčku
agenta. Místo skutečného modelu v nich hraje `ScriptedModel` z Agents SDK předem daný scénář, takže se
dá ověřit, že zápis proběhne jen po potvrzení a po zamítnutí se nic nezapíše.

## Ukázkový rozhovor

```
🧑 Které knihy nejsou skladem?
🧑 Kdo je náš nejlepší zákazník podle útraty?
🧑 Jaké byly tržby v listopadu 2026?
🧑 A kolik je to bez 21 % DPH?
🧑 Kolik kusů knih Karla Čapka máme skladem a kdy Čapek zemřel?
🧑 Jana Nováková chce 2× Saturnin.
     ⚠️  Nová objednávka: 2× Saturnin pro Jana Nováková, celkem 558 Kč. Provést? (a/n) a
🧑 Objednej Petrovi Svobodovi 3 kusy Duny.      → po potvrzení upozorní, že Duna došla
🧑 Zruš objednávku 1.                           → odmítne, objednávka je už doručená
```

## Soubory

```
agent.py           agent, instrukce, smyčka ReAct, potvrzování zápisů a chat
mcp_server.py      MCP server s databázovými nástroji
tools.py           nástroje ve frameworku (Wikipedie, kalkulačka, datum)
init_db.py         vytvoření ukázkové databáze (spustit znovu = návrat do výchozího stavu)
tests/             testy nástrojů a celé smyčky agenta
```
