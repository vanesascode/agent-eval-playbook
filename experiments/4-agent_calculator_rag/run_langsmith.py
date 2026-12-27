"""Experiment 4: the agent of experiment 3, plus a memory of facts that it can search (RAG).

The memory is in memory.py. To look inside it, show_memory.py.

Run it from experiments/:  uv run python 4-agent_calculator_rag/run_langsmith.py
"""

import sys
import time
from pathlib import Path

from langchain.agents import create_agent
from langchain.agents.middleware import ToolRetryMiddleware
from langchain_mcp_adapters.tools import load_mcp_tools

from memory import facts_found, open_memory, prepare_memory

sys.path.insert(0, str(Path(__file__).parents[1]))  # so that `shared` is found
from shared.agent import build_answer  # noqa: E402
from shared.langsmith_run import run_experiment  # noqa: E402
from shared.model import build_llm, waited_so_far  # noqa: E402
from shared.prompts import PAYOUT_TOOL_LINE, RECORD_LINE, make_system_prompt, make_user_prompt  # noqa: E402
from shared.tools import calculate_payout, record_decision  # noqa: E402

MEMORY_LINE = "Before you decide, search your memory for any product, event or place in the claim that you need to know more about.\n"
SYSTEM_PROMPT = make_system_prompt(RECORD_LINE, PAYOUT_TOOL_LINE, MEMORY_LINE)
llm = build_llm()


def build_agent(memory_search):
    """The agent of experiment 3 plus the search in the memory. This is agentic RAG: the agent chooses when to search and for what."""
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
        # handle_tool_errors=False: a search that fails raises an error, which is what makes ToolRetryMiddleware try again.
        agent = build_agent(await load_mcp_tools(session, handle_tool_errors=False))
        # Stopwatch: it starts with the server already running. We note the time and how long the limiter has made us wait so far.
        waited, start = waited_so_far(), time.time()
        try:
            result = await agent.ainvoke({"messages": [{"role": "user", "content": make_user_prompt(claim)}]})
        except Exception as error:
            # It is raised outside the `async with`: inside, the MCP session wraps it in an "unhandled errors in a TaskGroup"
            # and the reason (for example, a 429) would not be seen in LangSmith.
            failure = error
        # Total seconds minus what the limiter made us wait = model + searches (`speed` column).
        seconds = time.time() - start - (waited_so_far() - waited)
    if failure:
        raise failure
    return {**build_answer(claim, result["messages"], seconds), "retrieved": facts_found(result["messages"])}


if __name__ == "__main__":
    run_experiment(
        decide,
        script=__file__,
        technique="Agent + payout tool + RAG",
        kind="Agent",
        description="The agent with the payout tool, which can also search a memory of facts in Qdrant",
        prepare=prepare_memory,
    )
