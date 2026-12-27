"""Experiment 6: the agent of experiment 3, working several claims at once.

The graph that hands out the claims, and how the retries work, are in graph.py. To try it for free, check_parallel.py.

Run it from experiments/:  uv run python 6-graph_parallel_agents/run_langsmith.py
"""

import sys
from pathlib import Path

from langchain.agents import create_agent
from langsmith.utils import get_tracer_project

sys.path.insert(0, str(Path(__file__).parents[1]))  # so that `shared` is found
from graph import build_dispatcher, run_dispatcher, show_summary  # noqa: E402
from shared.agent import run_agent  # noqa: E402
from shared.colors import style  # noqa: E402
from shared.langsmith_run import run_experiment  # noqa: E402
from shared.model import build_llm  # noqa: E402
from shared.prompts import PAYOUT_TOOL_LINE, RECORD_LINE, make_system_prompt  # noqa: E402
from shared.reports import show_timeline  # noqa: E402
from shared.settings import MAX_REQUESTS_PER_MINUTE  # noqa: E402
from shared.tools import calculate_payout, record_decision  # noqa: E402

# How many claims are worked at the same time, at most. Try 5 first, and then 25 (all of them).
MAX_CONCURRENCY = 5

# Exactly the agent of experiment 3. If you change one, change the other: if not, you cannot compare them.
payout_agent = create_agent(
    model=build_llm(),
    tools=[record_decision, calculate_payout],
    system_prompt=make_system_prompt(RECORD_LINE, PAYOUT_TOOL_LINE),
)

batches = []  # the answers of each batch (one for each repetition), to draw them at the end


def work_batch(claims):
    """Work all the claims with the dispatcher, print how it went and return the answers."""
    dispatcher = build_dispatcher(lambda: claims, lambda claim: run_agent(payout_agent, claim))
    answers, summary = run_dispatcher(dispatcher, MAX_CONCURRENCY)
    show_summary(summary, MAX_CONCURRENCY)
    print(f"  In LangSmith, the whole batch is the trace 'Batch with {MAX_CONCURRENCY} at once', in the project '{get_tracer_project()}'\n")
    batches.append(answers)
    return answers


if __name__ == "__main__":
    if MAX_REQUESTS_PER_MINUTE:
        print(
            f"{style('WARNING', 'warning')}: MAX_REQUESTS_PER_MINUTE is {MAX_REQUESTS_PER_MINUTE}, so the calls of all the agents go out one by one, one every "
            f"{60 / MAX_REQUESTS_PER_MINUTE:.1f} s.\nWorking several claims at once will save hardly any time. To see the difference, set it to None in shared/settings.py\n"
        )
    try:
        run_experiment(
            script=__file__,
            technique="Agent + payout tool, in parallel",
            kind="Agent",
            description=f"The agent with the payout tool, working up to {MAX_CONCURRENCY} claims at once",
            work_batch=work_batch,
            metadata={"max_concurrency": MAX_CONCURRENCY},
        )
    finally:
        # The charts go last: if one could not be drawn, the scores of a batch that is already paid for are safe in LangSmith.
        # And in a `finally`, because when every claim has failed is when it helps the most to see them.
        for answers in batches:
            show_timeline(answers, f"Claims worked at the same time (MAX_CONCURRENCY = {MAX_CONCURRENCY})")
