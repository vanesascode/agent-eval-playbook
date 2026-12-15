"""Everything the baseline experiment does that does not depend on the platform (Langfuse or LangSmith).

  - the data: claims, handlers' decisions (labels), policy records, policy wording
  - the agent: prompt, `record_decision` tool, LLM
  - `decide`: run the agent on one claim and read back its recorded decision
  - the scoring: is_right, mistake_cost, kappa, score_table, run_scores
  - the pandas / plotly views

The platform files (run_langfuse.py / _langsmith.py) only add: the dataset upload,
the call that runs the experiment, and the wrappers that adapt the scoring to each platform's API.
"""

import json
import os
import sys
import time
from pathlib import Path
from typing import Literal

import pandas as pd
import plotly.express as px
from dotenv import load_dotenv
from langchain.agents import create_agent
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI

load_dotenv(override=True)

# The model, the reasoning effort, TINY and N_TIMES are written once, in experiments/model_effort_times_variables.py.
sys.path.insert(0, str(Path(__file__).parents[1]))
from model_effort_times_variables import (  # noqa: E402
    N_TIMES,
    TINY,
    MODEL,
    OPENROUTER_BASE_URL,
    REASONING_EFFORT,
    call_cost,
    experiment_name,
    rate_limiter,
    waited_so_far,
)

DATA = Path(__file__).parents[2] / "data"
DATASET = "harder-claims"


DECISIONS = ["approve", "decline", "refer"]
WRONGFUL_DECLINE = 1500  # cost ($) of declining a claim the handler approved or referred
NEEDLESS_REFERRAL = 50  # cost ($) of referring a claim the handler decided


# ---------------------------------------------------------------------------
# 1. The data
# ---------------------------------------------------------------------------

def load(name):
    """Read one of the JSON files of the harder claims."""
    return json.loads((DATA / "evals" / "harder" / name).read_text(encoding="utf-8"))


claims = load("claims.json")
labels = {decision["claim_id"]: decision for decision in load("decisions.json")}
policies = {policy["policy_id"]: policy for policy in load("policies.json")}
policy_wording = (DATA / "policy_wording.md").read_text(encoding="utf-8")


def expected_output(claim):
    """What goes in the dataset as the right answer for a claim: the handler's decision."""
    label = labels[claim["claim_id"]]
    return {"decision": label["decision"], "payout": label["payout"], "reason": label["reason"]}


def is_tiny(claim):
    """True for the 5 claims kept when TINY = True."""
    return labels[claim["claim_id"]]["tiny"]


def claims_overview():
    """One row per claim, with the handler's decision and payout."""
    rows = []
    for claim in claims:
        label = labels[claim["claim_id"]]
        rows.append({
            "claim_id": claim["claim_id"],
            "summary": claim["summary"],
            "items": len(claim["items"]), # items es el número de líneas que lleva la reclamación, es decir, cuántos objetos o gastos pide el cliente.
            "amount_claimed": claim["amount_claimed"],
            "decision": label["decision"],
            "payout": label["payout"],
            "tiny": label["tiny"],
        })
    return pd.DataFrame(rows)

######### print(f"Tabla de lo que debería ser:\n\n{claims_overview()}")
# ---------------------------------------------------------------------------
# 2. The agent
# ---------------------------------------------------------------------------

INSTRUCTIONS = """You are a claims handler at a Travel Insurance company.
Decide the claim you are given, using the policy wording below and the customer's policy record.

Choose one decision:
- approve: the wording covers the claim and the required documents are attached. Work out the payout using section 10.
- decline: the wording does not cover the claim.
- refer: a colleague needs to look at it, because a required document is missing, or the story and the documents disagree, or the wording does not settle the question.

Use your tools to record your decision.
"""


def make_user_prompt(claim):
    """The customer's policy record and the claim, as JSON."""
    policy = policies[claim["policy_id"]]
    return f"""# Policy record

{json.dumps(policy, indent=2)}

# Claim

{json.dumps(claim, indent=2)}
"""
######### print(f"\n\nEl prompt para una claim:\n\n{make_user_prompt(claims[0])}")

# Decisions recorded by the agent's tool, keyed by claim id. `decide` reads the answer from here.
recorded = {}


@tool(parse_docstring=True)
def record_decision(claim_id: str, rationale: str, decision: Literal["approve", "decline", "refer"], payout: float) -> str:
    """Record the decision on a claim in the claims system.

    Args:
        claim_id: The claim's id
        rationale: 2-3 sentences to explain the decision along with the relevant section of the policy
        decision: The decision on the claim
        payout: The amount to pay in US dollars, or 0 for a decline or a referral
    """
    # 2 reglas de negocio (ESTOS MENSAJES SON PARA EL MODELO, NO PARA EL USUARIO!):
    if claim_id in recorded:
        # El modelo no puede corregirse: si ya hay una decisión registrada, no puede cambiarla. Esto es para que el modelo aprenda a ser cuidadoso y no se contradiga.
        return f"A decision is already recorded on {claim_id}, and decisions are final"
    if decision == "approve" and payout <= 0:
        # El modelo ve el mensaje y puede reintentarlo con otro importe. 
        return "An approval needs a payout above zero"
    recorded[claim_id] = {"decision": decision, "payout": payout, "rationale": rationale}
    return f"Recorded {decision} on {claim_id}"



llm = ChatOpenAI(
    model=MODEL,
    base_url=OPENROUTER_BASE_URL,
    api_key=os.getenv("OPENROUTER_API_KEY"),
    reasoning_effort=REASONING_EFFORT,
    # Espera entre llamadas para no pasar de MAX_REQUESTS_PER_MINUTE (límite de OpenRouter para cuentas nuevas, error 429).
    # Explicación en model_effort_times_variables.py.
    rate_limiter=rate_limiter,
    timeout=120,
    max_retries=5,
)

# Baseline: the agent works out each payout itself, following section 10 of the policy wording.
baseline_agent = create_agent(model=llm, tools=[record_decision], system_prompt=f"{INSTRUCTIONS}\n{policy_wording}\n") # AGENT
print(f"\nBaseline agent graph:\n\n {baseline_agent.get_graph().draw_ascii()}")

def decide(agent, claim, config=None): # AGENT_ACTION
    """Run an agent on one claim and return its decision, with the cost of its model calls.

    `config` is how a platform attaches tracing (Langfuse passes a callback handler; LangSmith passes nothing).
    """
    # Cronómetro: anotamos la hora y cuánto había esperado ya el limitador, para medir solo lo que tarda el modelo.
    waited, start = waited_so_far(), time.time()
    result = agent.invoke({"messages": [{"role": "user", "content": make_user_prompt(claim)}]}, config=config)
    # Segundos totales menos lo que el limitador nos hizo esperar = lo que tardó de verdad el modelo (columna `speed`).
    seconds = time.time() - start - (waited_so_far() - waited)
    # If the agent never called record_decision, the claim would go to a handler: count it as a referral. - dict.get(k, d) devuelve recorded[k] si k está en el diccionario, o d si no está
    answer = recorded.get(claim["claim_id"], {"decision": "refer", "payout": 0.0, "rationale": "Nothing recorded"})
    # The cost is what OpenRouter charged for the model calls (it comes in each AI message). Messages that are not from the AI (system, user, tool) are ignored.
    cost = call_cost(result["messages"])
    print(f"{claim['claim_id']}: {answer['decision']} ${answer['payout']:,.2f}")
    return {**answer, "cost": cost, "seconds": round(seconds, 2)}


# ---------------------------------------------------------------------------
# 3. Scoring
# ---------------------------------------------------------------------------

def is_right(answer, expected):
    """True when the decision matches the handler's and the payout is within a dollar."""
    return answer["decision"] == expected["decision"] and abs(answer["payout"] - expected["payout"]) <= 1


def mistake_cost(answer, expected):
    """What the agent's answer costs the travel insurance company, against the handler's decision."""
    if answer["decision"] == expected["decision"]:
        return abs(answer["payout"] - expected["payout"]) if answer["decision"] == "approve" else 0
    if answer["decision"] == "decline":
        return WRONGFUL_DECLINE
    if answer["decision"] == "approve":
        return answer["payout"]
    return NEEDLESS_REFERRAL


def kappa(table):
    """Cohen's kappa for the agent's decisions against the handlers'."""

    # table["agent"] y table["handler"] son Series (columnas) - == entre dos Series compara elemento a elemento (por posición del índice) y devuelve otra Series de booleanos: True donde coinciden - .mean() sobre booleanos trata True como 1 y False como 0, así que da la proporción de aciertos. Es la accuracy de decisión (decision_accuracy). Si coinciden 7 de 10, vale 0,7:
    observed = (table["agent"] == table["handler"]).mean()
    ### Esto es la accuracy normal: el agente acertó el 70 %.
# ┌───────┬─────────┬─────────┬─────────────┐
# │ claim │ handler │  agent  │ ¿coinciden? │
# ├───────┼─────────┼─────────┼─────────────┤
# │ 1     │ approve │ approve │ ✅          │
# ├───────┼─────────┼─────────┼─────────────┤
# │ 2     │ approve │ approve │ ✅          │
# ├───────┼─────────┼─────────┼─────────────┤
# │ 3     │ approve │ approve │ ✅          │
# ├───────┼─────────┼─────────┼─────────────┤
# │ 4     │ approve │ approve │ ✅          │
# ├───────┼─────────┼─────────┼─────────────┤
# │ 5     │ approve │ refer   │ ❌          │
# ├───────┼─────────┼─────────┼─────────────┤
# │ 6     │ refer   │ refer   │ ✅          │
# ├───────┼─────────┼─────────┼─────────────┤
# │ 7     │ refer   │ refer   │ ✅          │
# ├───────┼─────────┼─────────┼─────────────┤
# │ 8     │ refer   │ approve │ ❌          │
# ├───────┼─────────┼─────────┼─────────────┤
# │ 9     │ decline │ decline │ ✅          │
# ├───────┼─────────┼─────────┼─────────────┤
# │ 10    │ decline │ approve │ ❌          │
# └───────┴─────────┴─────────┴─────────────┘

    # value_counts() cuenta cuántas veces aparece cada valor. Con normalize=True devuelve proporciones en lugar de conteos - El resultado es una Series cuyo índice son las decisiones y cuyos valores suman 1. Por ejemplo: approve 0.6, refer 0.3, decline 0.1. - Importante: solo incluye las decisiones que aparecen. Si el agente nunca declinó, decline no está en el índice.
    agent_share = table["agent"].value_counts(normalize=True)
    # Lo mismo para los handlers:
    handler_share = table["handler"].value_counts(normalize=True)
    ### Cada columna suma 1. Esto responde a: "¿con qué frecuencia usa cada uno cada decisión?"
# ┌──────────┬──────────────────────────────┬───────────────────────────────┐
# │ decisión │ agente (cuenta → proporción) │ handler (cuenta → proporción) │
# ├──────────┼──────────────────────────────┼───────────────────────────────┤
# │ approve  │ 6 → 0,6                      │ 5 → 0,5                       │
# ├──────────┼──────────────────────────────┼───────────────────────────────┤
# │ refer    │ 3 → 0,3                      │ 3 → 0,3                       │
# ├──────────┼──────────────────────────────┼───────────────────────────────┤
# │ decline  │ 1 → 0,1                      │ 2 → 0,2                       │
# └──────────┴──────────────────────────────┴───────────────────────────────┘

    # Recorre las tres decisiones de la constante DECISIONS - Series.get(k, 0) funciona como dict.get: devuelve el valor si la etiqueta existe, o 0 si no. Esto resuelve el problema del punto 2: una decisión que nunca eligió el agente aporta 0 - Por cada decisión multiplica la probabilidad de que el agente la elija por la de que el handler la elija. Si los dos eligieran al azar e independientemente, esa sería la probabilidad de que coincidieran en esa decisión - sum(...) sobre la expresión generadora suma las tres. Es el acuerdo esperado por azar.
    expected = sum(agent_share.get(decision, 0) * handler_share.get(decision, 0) for decision in DECISIONS)
# ┌──────────┬──────────────────┬───────────┐
# │ decisión │ agente × handler │ resultado │
# ├──────────┼──────────────────┼───────────┤
# │ approve  │ 0,6 × 0,5        │ 0,30      │
# ├──────────┼──────────────────┼───────────┤
# │ decline  │ 0,1 × 0,2        │ 0,02      │
# ├──────────┼──────────────────┼───────────┤
# │ refer    │ 0,3 × 0,3        │ 0,09      │
# ├──────────┼──────────────────┼───────────┤
# │          │ suma             │ 0,41      │
# └──────────┴──────────────────┴───────────┘

    # - Numerador, 0,7 − 0,41 = 0,29: el agente acertó el 70 %, pero el 41 % lo habría conseguido sin mirar nada. Lo que de verdad aporta es la diferencia: 29 puntos. - Denominador, 1 − 0,41 = 0,59: lo máximo que se podría aportar por encima del azar. Perfecto es 100 %, y el azar ya da 41 %, así que quedan 59 puntos posibles. - Cociente: de los 59 puntos posibles, el agente consigue 29. Eso es el 49 % del camino entre "azar" y "perfecto".
    return (observed - expected) / (1 - expected)
    ### observed = 0.7
    # expected = 0.41000000000000003

    # (0.7 - 0.41000000000000003) / (1 - 0.41000000000000003)
    # = 0.29 / 0.59
    # = 0.49152542372881347 (el resultado final de la funcion de KAPPA)



def score_table(pairs):
    """One row for each claim in a run: the agent's answer beside the handler's, with the scores.

    `pairs` is a list of (claim_id, agent's output, handler's expected output). Each platform
    builds it from its own result objects.
    """
    rows = []
    for claim_id, answer, expected in pairs:
        rows.append({
            "claim_id": claim_id,
            "handler": expected["decision"],
            "agent": answer["decision"],
            "handler_payout": expected["payout"],
            "agent_payout": answer["payout"],
            "right": is_right(answer, expected),
            "mistake_cost": mistake_cost(answer, expected),
            "llm_cost": answer["cost"],
            "rationale": answer["rationale"],
        })
    return pd.DataFrame(rows).sort_values("claim_id")

# toma la tabla de una run (una fila por claim) y la resume en un diccionario con 8 métricas. Es el resumen que se manda a Langfuse y LangSmith como puntuaciones de la run, y el que average_scores promedia cuando repites el experimento
def run_scores(table):
    """The scores for a whole run."""
    # - agent_approvals: los claims que el agente aprobó.
    # - handler_approvals: los claims que el handler aprobó.
    # Hacen falta para precision y recall, que miran solo las aprobaciones.
    agent_approvals = table[table["agent"] == "approve"]
    handler_approvals = table[table["handler"] == "approve"]
    return {
        "decision_accuracy": (table["agent"] == table["handler"]).mean(), # 0,7
        "accuracy": table["right"].mean(), # misma decisión y payout a menos de $1. Es más estricta que la anterior. En el ejemplo: 0,7, porque suponemos que los payouts coinciden.
        "precision": (agent_approvals["handler"] == "approve").mean(), # Entre los claims que el agente aprobó, qué proporción aprobó también el handler. Responde a "cuando el agente aprueba, ¿acierta?". El agente aprobó 6 y el handler solo 4 de ellos: 4/6 = 0,67.
        "recall": (handler_approvals["agent"] == "approve").mean(), # Entre los claims que el handler aprobó, qué proporción aprobó el agente. Responde a "de lo que se debía aprobar, ¿cuánto encontró?". El handler aprobó 5 y el agente 4 de ellos: 4/5 = 0,8.
        "kappa": kappa(table), # 0,49
        "cost_of_mistakes": table["mistake_cost"].sum(), # En el ejemplo: $50 por derivar de más el claim 5, más lo que se pagó de más en los claims 8 y 10.
        "straight_through": (table["agent"] != "refer").mean(), # Proporción de claims que el agente decide sin derivar. Es una medida de autonomía: un agente que deriva todo nunca falla, pero tiene 0. En el ejemplo, el agente derivó 3 de 10: 0,7.
        "llm_cost": table["llm_cost"].sum(), #  Suma de lo que costaron las llamadas al modelo en toda la run, en dólares.
    }


def average_scores(table):
    """The scores for each run of an experiment, averaged over the runs."""
    return pd.DataFrame([run_scores(run_table) for _, run_table in table.groupby("run")]).mean()


# ---------------------------------------------------------------------------
# 4. Views (pandas / plotly)
# ---------------------------------------------------------------------------

def show_confusion_matrix(table, title):
    """Draw the confusion matrix, with the handler's decision on each row and the agent's in each column."""
    if os.getenv("NO_PLOTS"):  # run_experiment_with_various_models.py sets it, so that it does not open a browser tab for each run
        return
    matrix = pd.crosstab(table["handler"], table["agent"]).reindex(index=DECISIONS, columns=DECISIONS, fill_value=0)
    fig = px.imshow(matrix, text_auto=True, color_continuous_scale="Blues", labels={"x": "Agent", "y": "Handler", "color": "Claims"}, title=title)
    fig.show()


def show_report(baseline_table):
    """Print and draw the results of the baseline."""
    show_confusion_matrix(baseline_table, experiment_name("Baseline"))

    print("\nClaims the baseline got wrong (decision or amount):")
    # The rationale column is left out: each one is a whole paragraph and it makes the table too wide for the terminal.
    # The rationales are in LangSmith, and export_rationales_from_langsmith.py puts them in a CSV.
    wrong = baseline_table[~baseline_table["right"]].assign(payout_diff=lambda t: t["agent_payout"] - t["handler_payout"])
    columns = ["claim_id", "run", "handler", "agent", "handler_payout", "agent_payout", "payout_diff", "mistake_cost"]
    print(wrong.sort_values(["claim_id", "run"])[columns].to_string(index=False, float_format=lambda value: f"{value:,.2f}"))

    print("\nAverage scores:")
    print(average_scores(baseline_table).round(3))
