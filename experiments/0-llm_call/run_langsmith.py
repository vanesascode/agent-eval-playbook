"""Experiment 0: one call to the model, with no agent and no tools.

Run it from experiments/:  uv run python 0-llm_call/run_langsmith.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))  # so that `shared` is found
from shared.langsmith_run import run_experiment  # noqa: E402
from shared.prompts import make_system_prompt, make_user_prompt  # noqa: E402
from shared.reports import show_answer  # noqa: E402
from shared.structured_decision import ask_for_decision  # noqa: E402

SYSTEM_PROMPT = make_system_prompt()


def decide(claim): # AGENT_ACTION
    """Ask the model for its decision on one claim."""
    answer = ask_for_decision([("system", SYSTEM_PROMPT), ("user", make_user_prompt(claim))], claim["claim_id"])
    show_answer(claim["claim_id"], answer)
    return answer


if __name__ == "__main__":
    run_experiment(
        decide,
        script=__file__,
        technique="Single call",
        kind="LLM",
        description="One call to the model, with Structured Outputs: no agent and no tools",
    )
