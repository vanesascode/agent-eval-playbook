import json
import os
import sys
import time
from pathlib import Path
from typing import Literal

import pandas as pd
import plotly.express as px
from dotenv import load_dotenv
from langchain_openai import ChatOpenAI
from openai import ContentFilterFinishReasonError, LengthFinishReasonError
from pydantic import BaseModel, Field, ValidationError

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
WRONGFUL_DECLINE = 1500
NEEDLESS_REFERRAL = 50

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

# ---------------------------------------------------------------------------
# 2. The agent
# ---------------------------------------------------------------------------


INSTRUCTIONS = """You are a claims handler at a Travel Insurance company.
Decide the claim you are given, using the policy wording below and the customer's policy record.

Choose one decision:
- approve: the wording covers the claim and the required documents are attached. Work out the payout using section 10.
- decline: the wording does not cover the claim.
- refer: a colleague needs to look at it, because a required document is missing, or the story and the documents disagree, or the wording does not settle the question.
"""


def make_user_prompt(claim):
    """The customer's policy record and the claim, as JSON."""
    policy = policies[claim["policy_id"]]
    return f"""# Policy record

{json.dumps(policy, indent=2)}

# Claim

{json.dumps(claim, indent=2)}
"""


class ClaimDecision(BaseModel):
    """A claims handler's decision on one claim."""

    # The rationale comes before the decision, so the model thinks the claim through before it decides.
    rationale: str = Field(description="2-3 sentences to explain the decision along with the relevant section of the policy")
    decision: Literal["approve", "decline", "refer"]
    payout: float = Field(description="The amount to pay in US dollars, or 0 for a decline or a referral")


llm = ChatOpenAI(
    model=MODEL,
    base_url=OPENROUTER_BASE_URL,
    api_key=os.getenv("OPENROUTER_API_KEY"),
    reasoning_effort=REASONING_EFFORT,
    # Espera entre llamadas para no pasar de MAX_REQUESTS_PER_MINUTE (límite de OpenRouter para cuentas nuevas, error 429).
    # Explicación en model_effort_times_variables.py.
    rate_limiter=rate_limiter,
    # OpenRouter only sends the call to providers that support Structured Outputs.
    extra_body={"provider": {"require_parameters": True}},
    timeout=120,
    max_retries=5,
)

# No agent and no tools: one call to the model, which answers in the shape of ClaimDecision (Structured Outputs).
# include_raw=True also returns the model's own message, which has the tokens used.
single_call = llm.with_structured_output(ClaimDecision, include_raw=True)
SYSTEM_PROMPT = f"{INSTRUCTIONS}\n{policy_wording}\n"


def decide(chain, claim, config=None): # AGENT_ACTION
    """Ask the model for its decision on one claim, with the cost, the seconds it took (without the waiting for the rate limit) and the unusable replies it needed."""
    messages = [("system", SYSTEM_PROMPT), ("user", make_user_prompt(claim))]
    answer, cost, seconds, format_errors = None, 0.0, 0.0, 0

    # REINTENTOS (por qué existe este bucle)
    # Le pedimos al modelo UN solo JSON, por ejemplo {"decision": "approve", "payout": 1335.9, ...}. De vez en cuando
    # contesta mal: por ejemplo escribe el mismo JSON dos veces seguidas ({...}{...}). Nuestro programa espera
    # un único JSON y, al encontrar texto de más después del primero, lanza un ValidationError ("trailing characters").
    # No es un fallo nuestro ni algo que dependa del claim: es un despiste ocasional del modelo, y si se le vuelve a
    # preguntar casi siempre contesta bien. Por eso lo volvemos a intentar, hasta 3 veces.
    #
    # CONTROL DE ESTOS FALLOS: cada respuesta inutilizable se cuenta en `format_errors` (sale en la tabla de modelos).
    # Si las 3 salen mal, el claim FALLA (raise, abajo): no se disfraza de "refer", porque "no supo contestar" no es lo
    # mismo que "decidió derivarlo". Ese claim sale en la columna `failed` y no se puntúa.
    for attempt in range(1, 4):
        # Cronómetro: hora y espera acumulada del limitador, para medir solo lo que tarda el modelo (columna `speed`).
        waited, start = waited_so_far(), time.time()
        try:
            result = chain.invoke(messages, config=config)
        except (ValidationError, LengthFinishReasonError, ContentFilterFinishReasonError) as error:
            # Tres formas de respuesta inutilizable: JSON mal formado (ValidationError), cortada por ser demasiado
            # larga (LengthFinishReasonError) o bloqueada por el filtro de contenido (ContentFilterFinishReasonError).
            # El coste de un intento así se pierde: no hay mensaje del que leerlo.
            format_errors += 1
            last_error = error
            print(f"{claim['claim_id']}: {type(error).__name__} on try {attempt}, asking again")
            continue
        seconds = time.time() - start - (waited_so_far() - waited)
        cost += call_cost([result["raw"]])  # aunque la respuesta no sirva, esta llamada sí tiene coste
        if result["parsed"] is None:
            format_errors += 1  # la respuesta llegó, pero no encaja con ClaimDecision
            last_error = result["parsing_error"]
            print(f"{claim['claim_id']}: unusable reply on try {attempt}, asking again")
            continue
        answer = result["parsed"].model_dump()
        break

    if answer is None:
        raise RuntimeError(f"{claim['claim_id']}: no usable reply after 3 tries ({type(last_error).__name__})") from last_error
    print(f"{claim['claim_id']}: {answer['decision']} ${answer['payout']:,.2f}")
    return {**answer, "cost": cost, "seconds": round(seconds, 2), "format_errors": format_errors}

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
    observed = (table["agent"] == table["handler"]).mean()
    agent_share = table["agent"].value_counts(normalize=True)
    handler_share = table["handler"].value_counts(normalize=True)
    expected = sum(agent_share.get(decision, 0) * handler_share.get(decision, 0) for decision in DECISIONS)
    return (observed - expected) / (1 - expected)


def score_table(pairs):
    """One row for each claim in a run: the agent's answer beside the handler's, with the scores."""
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


def run_scores(table): # RUN_SCORES
    """The scores for a whole run."""
    agent_approvals = table[table["agent"] == "approve"]
    handler_approvals = table[table["handler"] == "approve"]
    return {
        "decision_accuracy": (table["agent"] == table["handler"]).mean(),
        "accuracy": table["right"].mean(),
        "precision": (agent_approvals["handler"] == "approve").mean(),
        "recall": (handler_approvals["agent"] == "approve").mean(),
        "kappa": kappa(table),
        "cost_of_mistakes": table["mistake_cost"].sum(),
        "straight_through": (table["agent"] != "refer").mean(),
        "llm_cost": table["llm_cost"].sum(),
    }




# ---------------------------------------------------------------------------
# 4. Views (pandas / plotly)
# ---------------------------------------------------------------------------

def average_scores(table):
    """The scores for each run of an experiment, averaged over the runs."""
    return pd.DataFrame([run_scores(run_table) for _, run_table in table.groupby("run")]).mean()


def claims_overview():
    """One row per claim, with the handler's decision and payout."""
    rows = []
    for claim in claims:
        label = labels[claim["claim_id"]]
        rows.append({
            "claim_id": claim["claim_id"],
            "summary": claim["summary"],
            "items": len(claim["items"]),
            "amount_claimed": claim["amount_claimed"],
            "decision": label["decision"],
            "payout": label["payout"],
            "tiny": label["tiny"],
        })
    return pd.DataFrame(rows)


def show_confusion_matrix(table, title):
    """Draw the confusion matrix, with the handler's decision on each row and the agent's in each column."""
    if os.getenv("NO_PLOTS"):  # run_experiment_with_various_models.py sets it, so that it does not open a browser tab for each run
        return
    matrix = pd.crosstab(table["handler"], table["agent"]).reindex(index=DECISIONS, columns=DECISIONS, fill_value=0)
    fig = px.imshow(matrix, text_auto=True, color_continuous_scale="Blues", labels={"x": "Agent", "y": "Handler", "color": "Claims"}, title=title)
    fig.show()


def show_report(table, title):
    """Draw and print the results of one experiment."""
    show_confusion_matrix(table, title)

    print(f"\nClaims where {title} got the decision or the amount wrong:")
    wrong = table[~table["right"]].assign(payout_diff=lambda t: t["agent_payout"] - t["handler_payout"])
    columns = ["claim_id", "run", "handler", "agent", "handler_payout", "agent_payout", "payout_diff", "mistake_cost"]
    print(wrong.sort_values(["claim_id", "run"])[columns].to_string(index=False, float_format=lambda value: f"{value:,.2f}"))

    print(f"\n{title}: average scores")
    print(average_scores(table).round(3))
