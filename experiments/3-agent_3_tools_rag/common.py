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
from langchain.agents.middleware import ToolRetryMiddleware
from langchain_core.tools import tool
from langchain_mcp_adapters.tools import load_mcp_tools
from langchain_openai import ChatOpenAI

from memory import facts_found, open_memory, prepare_memory

load_dotenv(override=True)

# The model, the reasoning effort, TINY and N_TIMES are written once, in experiments/model_effort_times_variables.py,
# and the data (which dataset, its claims, the handlers' decisions) in experiments/claims_dataset.py.
sys.path.insert(0, str(Path(__file__).parents[1]))
from claims_dataset import (  # noqa: E402
    DATASET,
    DATASET_DESCRIPTION,
    claims,
    expected_output,
    is_tiny,
    labels,
    policies,
    policy_wording,
    reject_other_arguments,
    show_claims_to_run,
)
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

# The payout calculator is the one of experiment 2, not a copy: between the two experiments only the memory changes.
sys.path.append(str(Path(__file__).parents[1] / "2-agent_2_tools"))
from payout_calculator import Benefit, Line, Payout, work_out_payout  # noqa: E402


DECISIONS = ["approve", "decline", "refer"]
WRONGFUL_DECLINE = 1500
NEEDLESS_REFERRAL = 50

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

PAYOUT_TOOL_LINE = "Use the payout tool to work out the payout on an approved claim, and record the payout it returns.\n"

MEMORY_LINE = "Before you decide, search your memory for any product, event or place in the claim that you need to know more about.\n"


def make_user_prompt(claim):
    """The customer's policy record and the claim, as JSON."""
    policy = policies[claim["policy_id"]]
    return f"""# Policy record

{json.dumps(policy, indent=2)}

# Claim

{json.dumps(claim, indent=2)}
"""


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
    if claim_id in recorded:
        return f"A decision is already recorded on {claim_id}, and decisions are final"
    if decision == "approve" and payout <= 0:
        return "An approval needs a payout above zero"
    recorded[claim_id] = {"decision": decision, "payout": payout, "rationale": rationale}
    return f"Recorded {decision} on {claim_id}"


@tool(parse_docstring=True)
def calculate_payout(policy_id: str, benefit: Benefit, lines: list[Line], paid_by_others: float = 0.0) -> Payout:
    """Work out the payout on an approved claim with the company's payout rules.

    Args:
        policy_id: The customer's policy id
        benefit: The benefit the claim is paid under
        lines: The covered items and expenses, one for each line of the claim, with any excluded ones left out. A pair or a set counts as one item
        paid_by_others: Anything a carrier, hotel or other party has paid or refunded for the same loss

    Returns:
        The calculation, the payout and whether it needs sign-off
    """
    return work_out_payout(policies[policy_id], benefit, lines, paid_by_others)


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

SYSTEM_PROMPT = f"{INSTRUCTIONS}{PAYOUT_TOOL_LINE}{MEMORY_LINE}\n{policy_wording}\n"


def build_agent(memory_search):
    """The agent of experiment 2 plus the search in the memory. This is agentic RAG: the agent chooses when to search and for what."""
    return create_agent(
        model=llm,
        tools=[record_decision, calculate_payout, *memory_search],
        system_prompt=SYSTEM_PROMPT,
        middleware=[ToolRetryMiddleware(max_retries=3)],  # a search that fails is tried again
    )


async def decide(claim): # AGENT_ACTION
    """Run the agent on one claim and return its decision, the cost of its model calls and the facts its searches found."""
    result, failure = None, None
    # One memory server for each claim. It is read-only: the agent can search, but it cannot change the memory.
    async with open_memory() as session:
        agent = build_agent(await load_mcp_tools(session))
        # Cronómetro: empieza con el servidor ya arrancado. Anotamos la hora y cuánto había esperado ya el limitador.
        waited, start = waited_so_far(), time.time()
        try:
            result = await agent.ainvoke({"messages": [{"role": "user", "content": make_user_prompt(claim)}]})
        except Exception as error:
            # Se lanza fuera del `async with`: dentro, la sesión MCP lo envuelve en un "unhandled errors in a TaskGroup"
            # y en LangSmith no se vería el motivo (por ejemplo, un 429).
            failure = error
        # Segundos totales menos lo que el limitador nos hizo esperar = modelo + búsquedas (columna `speed`).
        seconds = time.time() - start - (waited_so_far() - waited)
    if failure:
        raise failure
    answer = recorded.get(claim["claim_id"], {"decision": "refer", "payout": 0.0, "rationale": "Nothing recorded"})
    cost = call_cost(result["messages"])
    print(f"{claim['claim_id']}: {answer['decision']} ${answer['payout']:,.2f}")
    return {**answer, "cost": cost, "seconds": round(seconds, 2), "retrieved": facts_found(result["messages"])}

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


def found_fact(answer, expected):
    """For a claim that needs a fact from the knowledge base, whether the agent's searches brought it back.

    None when it does not apply: the claim needs no fact, or the agent has no memory (experiments 0, 1 and 2).
    """
    if not expected.get("needs") or "retrieved" not in answer:
        return None
    return all(fact in answer["retrieved"] for fact in expected["needs"])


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
            "found_fact": found_fact(answer, expected),
            "llm_cost": answer["cost"],
            "rationale": answer["rationale"],
        })
    return pd.DataFrame(rows).sort_values("claim_id")


def run_scores(table): # RUN_SCORES
    """The scores for a whole run."""
    agent_approvals = table[table["agent"] == "approve"]
    handler_approvals = table[table["handler"] == "approve"]
    scores = {
        "decision_accuracy": (table["agent"] == table["handler"]).mean(),
        "accuracy": table["right"].mean(),
        "precision": (agent_approvals["handler"] == "approve").mean(),
        "recall": (handler_approvals["agent"] == "approve").mean(),
        "kappa": kappa(table),
        "cost_of_mistakes": table["mistake_cost"].sum(),
        "straight_through": (table["agent"] != "refer").mean(),
        "llm_cost": table["llm_cost"].sum(),
    }
    found = table["found_fact"].dropna()
    if len(found):  # no claim of the "harder" dataset needs a fact, so there the score does not exist
        scores["found_fact"] = found.astype(float).mean()
    return scores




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
    columns = ["claim_id", "run", "handler", "agent", "handler_payout", "agent_payout", "payout_diff", "mistake_cost", "found_fact"]
    print(wrong.sort_values(["claim_id", "run"])[columns].to_string(index=False, float_format=lambda value: f"{value:,.2f}"))

    print(f"\n{title}: average scores")
    print(average_scores(table).round(3))
