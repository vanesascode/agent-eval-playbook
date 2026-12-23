"""Experiment 4: the tools of experiment 2 in a LangGraph graph that saves every step and stops for a person's approval.

The graph is in graph.py and the database in database.py. It needs DATABASE_URL in .env (a Supabase project).
To see the claims that are waiting and approve them, show_checkpoints.py.

Run it from experiments/:  uv run python 4-agent_langgraph_checkpoints/run_langsmith.py
"""

import sys
import time
from pathlib import Path

from langchain_core.messages import HumanMessage, SystemMessage

sys.path.insert(0, str(Path(__file__).parents[1]))  # so that `shared` is found
from database import open_database  # noqa: E402
from graph import build_graph, new_thread_id, show_graph, start  # noqa: E402
from shared.langsmith_run import run_experiment  # noqa: E402
from shared.model import build_llm, call_cost, waited_so_far  # noqa: E402
from shared.prompts import make_system_prompt  # noqa: E402
from shared.reports import show_answer  # noqa: E402
from shared.structured_decision import ask_for_decision  # noqa: E402
from shared.tools import calculate_payout  # noqa: E402

# There is no tool to record the decision, as in experiment 2: the agent says it in its reply, and the decide step records it.
DECISION_LINE = "\nUse the payout tool to work out the payout on an approved claim. When you have decided, give your decision, the payout it returns and your reasons.\n"
SYSTEM_MESSAGE = SystemMessage(make_system_prompt(DECISION_LINE))
model_with_tools = build_llm().bind_tools([calculate_payout])


def call_agent(messages):
    """The model's next message."""
    return model_with_tools.invoke([SYSTEM_MESSAGE, *messages])


def call_decision(messages, claim_id):
    """The model's decision, after its work with the tools."""
    return ask_for_decision([SYSTEM_MESSAGE, *messages, HumanMessage("Record your decision on this claim.")], claim_id)


def decide(graph, claim): # AGENT_ACTION
    """Run the graph on one claim and return the agent's decision. If it is waiting for approval, the decision is already made."""
    thread_id = new_thread_id(claim["claim_id"])
    # Stopwatch: total seconds minus what the limiter made us wait = model + saving each step in the database (`speed` column).
    waited, begin = waited_so_far(), time.time()
    state = start(graph, claim, thread_id)
    seconds = time.time() - begin - (waited_so_far() - waited)

    answer = {
        "decision": state["decision"],
        "payout": state["payout"],
        "rationale": state["rationale"],
        "cost": call_cost(state["messages"]) + state["decision_cost"],
        "seconds": round(seconds, 2),
        "format_errors": state["format_errors"],
        "thread_id": thread_id,  # to find this claim in the database from LangSmith
        "waiting_for_approval": "__interrupt__" in state,
    }
    show_answer(claim["claim_id"], answer)
    return answer


if __name__ == "__main__":
    with open_database() as pool:
        graph = build_graph(pool, call_agent, call_decision)
        show_graph(graph)
        run_experiment(
            lambda claim: decide(graph, claim),
            script=__file__,
            technique="Agent (LangGraph) + payout tool + checkpoints",
            kind="Agent",
            description="The agent as a LangGraph graph that saves every step in Postgres and stops for approval over $1,000",
        )
    print("\nThe claims that need approval are waiting in the database: uv run python 4-agent_langgraph_checkpoints/show_checkpoints.py")
