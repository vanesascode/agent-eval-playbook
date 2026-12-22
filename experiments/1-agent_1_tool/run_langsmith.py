"""Experiment 1, the baseline: an agent with one tool, to record its decision.

Run it from experiments/:  uv run python 1-agent_1_tool/run_langsmith.py
"""

import sys
from pathlib import Path

from langchain.agents import create_agent

sys.path.insert(0, str(Path(__file__).parents[1]))  # so that `shared` is found
from shared.agent import run_agent  # noqa: E402
from shared.langsmith_run import run_experiment  # noqa: E402
from shared.model import build_llm  # noqa: E402
from shared.prompts import RECORD_LINE, make_system_prompt  # noqa: E402
from shared.tools import record_decision  # noqa: E402

# Baseline: the agent works out each payout itself, following section 10 of the policy wording.
baseline_agent = create_agent(model=build_llm(), tools=[record_decision], system_prompt=make_system_prompt(RECORD_LINE)) # AGENT
# The first thing that happens is that the baseline agent is loaded and its graph is printed.
print(f"\nBaseline agent graph:\n\n {baseline_agent.get_graph().draw_ascii()}")


def decide(claim):
    """The agent's decision on one claim."""
    return run_agent(baseline_agent, claim)


if __name__ == "__main__":
    run_experiment(
        decide,
        script=__file__,
        technique="Agent + record_decision",
        kind="Agent",
        description="The agent works out each payout itself",
    )
