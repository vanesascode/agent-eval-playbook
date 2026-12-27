"""Experiment 3: the agent of experiment 2, plus a payout calculator.

Run it from experiments/:  uv run python 3-agent_calculator/run_langsmith.py
"""

import sys
from pathlib import Path

from langchain.agents import create_agent

sys.path.insert(0, str(Path(__file__).parents[1]))  # so that `shared` is found
from shared.agent import run_agent  # noqa: E402
from shared.langsmith_run import run_experiment  # noqa: E402
from shared.model import build_llm  # noqa: E402
from shared.prompts import PAYOUT_TOOL_LINE, RECORD_LINE, make_system_prompt  # noqa: E402
from shared.tools import calculate_payout, record_decision  # noqa: E402

payout_agent = create_agent(
    model=build_llm(),
    tools=[record_decision, calculate_payout],
    system_prompt=make_system_prompt(RECORD_LINE, PAYOUT_TOOL_LINE),
)


def decide(claim):
    """The agent's decision on one claim."""
    return run_agent(payout_agent, claim)


if __name__ == "__main__":
    run_experiment(
        decide,
        script=__file__,
        technique="Agent + payout tool",
        kind="Agent",
        description="The agent works out each payout with the payout tool",
    )
