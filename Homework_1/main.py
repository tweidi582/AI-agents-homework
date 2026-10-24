import os
import json
from openai import OpenAI
from dotenv import load_dotenv

# 1. Načtení proměnných ze souboru .env
load_dotenv()

# Kontrola přítomnosti API klíče
api_key = os.getenv("OPENAI_API_KEY")
if not api_key:
    raise ValueError("[CHYBA] Klíč OPENAI_API_KEY nebyl v souboru .env nalezen! Zkontroluj prosím nastavení.")

# 2. Inicializace klienta
client = OpenAI(
    api_key=api_key
)

# ---------------------------------------------------------
# 3. Definice konstant a implementace funkcí (nástrojů)
# ---------------------------------------------------------

CENIK_PLOTU = {
    "pletivovy_plot": 250,
    "panelovy_plot_3d": 450,
    "dreveny_plot": 600,
}

def vypocet_obvodu_pozemku(sirka: float, delka: float) -> dict:
    """
    Vypocita celkovy obvod obdelnikoveho pozemku v metrech.
    """
    if sirka <= 0 or delka <= 0:
        raise ValueError("Šířka a délka pozemku musí být kladná čísla.")
        
    obvod = 2 * (sirka + delka)
    return {"obvod_m": obvod}


def porovnani_plotu_s_budgetem(obvod: float, budget: float) -> dict:
    """
    Vypocita ceny pro ruzne typy plotu, porovna je s budgetem a vyhodnoti toleranci do 10 %.
    """
    if obvod <= 0 or budget < 0:
        raise ValueError("Obvod musí být kladný a budget nesmí být záporný.")
        
    varianty = {}
    
    for typ, cena_za_m in CENIK_PLOTU.items():
        celkova_cena = obvod * cena_za_m
        rozdil_proti_budgetu = celkova_cena - budget
        
        
        v_budgetu = celkova_cena <= budget
        v_toleranci_10_procent = not v_budgetu and (celkova_cena <= budget * 1.10)
        
        varianty[typ] = {
            "cena_za_m": cena_za_m,
            "celkova_cena": celkova_cena,
            "v_budgetu": v_budgetu,
            "v_toleranci_do_10_procent": v_toleranci_10_procent,
            "rozdil_kc": rozdil_proti_budgetu
        }
    
    return {
        "obvod_m": obvod,
        "uzivateluv_budget": budget,
        "varianty": varianty
    }


# ---------------------------------------------------------
# 4. Definice JSON schémat pro nástroje
# ---------------------------------------------------------
tools = [
    {
        "type": "function",
        "function": {
            "name": "vypocet_obvodu_pozemku",
            "description": "Vypocita celkovy obvod obdelnikoveho pozemku v metrech.",
            "parameters": {
                "type": "object",
                "properties": {
                    "sirka": {"type": "number", "description": "Sirka pozemku v metrech."},
                    "delka": {"type": "number", "description": "Delka pozemku v metrech."}
                },
                "required": ["sirka", "delka"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "porovnani_plotu_s_budgetem",
            "description": "Vypocita ceny pro ruzne typy plotu na zaklade obvodu a porovna je se zadanym budgetem.",
            "parameters": {
                "type": "object",
                "properties": {
                    "obvod": {"type": "number", "description": "Obvod pozemku v metrech."},
                    "budget": {"type": "number", "description": "Dostupny financni budget v Kc."}
                },
                "required": ["obvod", "budget"],
            },
        },
    },
]

available_functions = {
    "vypocet_obvodu_pozemku": vypocet_obvodu_pozemku,
    "porovnani_plotu_s_budgetem": porovnani_plotu_s_budgetem,
}


# ---------------------------------------------------------
# 5. Hlavní funkce se smyčkou a robustním ošetřením chyb
# ---------------------------------------------------------
def spust_agenta_s_historii(messages: list, model: str = "gpt-4o-mini", verbose: bool = True) -> str:
    krok = 1
    max_kroku = 5 
    
    while krok <= max_kroku:
        if verbose:
            print(f"\n[Krok {krok}] Volám OpenAI API (model: {model})...")
        
        response = client.chat.completions.create(
            model=model,
            messages=messages,
            tools=tools,
            tool_choice="auto",
        )

        response_message = response.choices[0].message

        # Pokud model nepožaduje volání žádné funkce, vracíme finální text
        if not response_message.tool_calls:
            print("\n[AI Agent - Finální odpověď]:")
            return response_message.content

        # Uložení požadavku asistenta do historie
        tool_calls_formatted = [
            {
                "id": tc.id,
                "type": "function",
                "function": {
                    "name": tc.function.name,
                    "arguments": tc.function.arguments,
                },
            }
            for tc in response_message.tool_calls
        ]
        
        messages.append({
            "role": "assistant",
            "tool_calls": tool_calls_formatted
        })

        # Zpracování nástrojů
        for tool_call in response_message.tool_calls:
            function_name = tool_call.function.name
            tool_id = tool_call.id

            try:
                function_args = json.loads(tool_call.function.arguments)
            except json.JSONDecodeError:
                error_msg = {"chyba": "Neplatný formát argumentů (JSON)."}
                messages.append({
                    "role": "tool",
                    "tool_call_id": tool_id,
                    "content": json.dumps(error_msg),
                })
                continue

            if verbose:
                print(f"[AI Agent] Chce spustit funkci: '{function_name}' s argumenty: {function_args}")


            if function_name in available_functions:
                try:
                    function_to_call = available_functions[function_name]
                    function_response = function_to_call(**function_args)
                    if verbose:
                        print(f"[NASTROJ] Výsledek: {function_response}")
                except Exception as e:
                    function_response = {"chyba": str(e)}
            else:
                print(f"[CHYBA] Neznámá funkce: {function_name}")
                function_response = {"chyba": f"Neznámá funkce '{function_name}'."}

            # Vždy vrátíme výsledek (nebo chybu) do historie s odpovídajícím tool_call_id
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tool_id,
                    "content": json.dumps(function_response),
                }
            )

        krok += 1
        
    # Vyvolání výjimky při překročení limitu kroků
    raise RuntimeError("[CHYBA] Dosaženo maximálního počtu kroků smyčky bez finální odpovědi.")


# ---------------------------------------------------------
# 6. Spuštění skriptu
# ---------------------------------------------------------
if __name__ == "__main__":
    messages = [
        {"role": "system", "content": "Jsi užitečný stavební asistent, který pomáhá s výběrem oplocení a rozpočtem."},
        {
            "role": "user", 
            "content": (
                "Mám obdélníkový pozemek o šířce 15 metrů a délce 25 metrů. "
                "Můj budget je 20000 Kč. Spočítej obvod pozemku, vyhodnoť ceny pro 3 typy plotu "
                "a porovnej je s budgetem. Pokud bude nějaká dražší varianta překračovat budget "
                "jen o malou část (do 10 %), navrhni ji jako zajímavou alternativu."
            )
        },
    ]

    finalni_odpoved = spust_agenta_s_historii(messages, model="gpt-4o-mini", verbose=False)
    
    print("\n--- Finální výsledek od agenta ---")
    print(finalni_odpoved)