"""Experiment 0: one call to the model, with no agent and no tools.

Run it from experiments/:  uv run python 0-llm_call/run_langsmith.py
"""

import sys
import time
from pathlib import Path
from typing import Literal

from openai import ContentFilterFinishReasonError, LengthFinishReasonError
from pydantic import BaseModel, Field, ValidationError

sys.path.insert(0, str(Path(__file__).parents[1]))  # so that `shared` is found
from shared.langsmith_run import run_experiment  # noqa: E402
from shared.model import build_llm, call_cost, waited_so_far  # noqa: E402
from shared.prompts import make_system_prompt, make_user_prompt  # noqa: E402
from shared.reports import show_answer  # noqa: E402


class ClaimDecision(BaseModel):
    """A claims handler's decision on one claim."""

    # The rationale comes before the decision, so the model thinks the claim through before it decides.
    rationale: str = Field(description="2-3 sentences to explain the decision along with the relevant section of the policy")
    decision: Literal["approve", "decline", "refer"]
    payout: float = Field(description="The amount to pay in US dollars, or 0 for a decline or a referral")


# OpenRouter only sends the call to providers that support Structured Outputs.
llm = build_llm(extra_body={"provider": {"require_parameters": True}})

# No agent and no tools: one call to the model, which answers in the shape of ClaimDecision (Structured Outputs).
# include_raw=True also returns the model's own message, which has the tokens used.
single_call = llm.with_structured_output(ClaimDecision, include_raw=True)
SYSTEM_PROMPT = make_system_prompt()


def decide(claim): # AGENT_ACTION
    """Ask the model for its decision on one claim, with the cost, the seconds it took (without the waiting for the rate limit) and the unusable replies it needed."""
    messages = [("system", SYSTEM_PROMPT), ("user", make_user_prompt(claim))]
    answer, cost, seconds, format_errors = None, 0.0, 0.0, 0

    # RETRIES (why this loop exists)
    # We ask the model for ONE single JSON, for example {"decision": "approve", "payout": 1335.9, ...}. Now and then it
    # answers badly: for example, it writes the same JSON twice in a row ({...}{...}). Our program expects a single
    # JSON and, when it finds extra text after the first one, it raises a ValidationError ("trailing characters").
    # It is not our mistake, nor something that depends on the claim: it is an occasional slip of the model, and if it is
    # asked again it almost always answers well. That is why we try again, up to 3 times.
    #
    # KEEPING TRACK OF THESE FAILURES: every unusable reply is counted in `format_errors` (shown in the table of models).
    # If all 3 are bad, the claim FAILS (raise, below): it is not disguised as a "refer", because "it could not answer" is
    # not the same as "it decided to refer it". That claim is shown in the `failed` column and is not scored.
    for attempt in range(1, 4):
        # Stopwatch: the time and how long the limiter has made us wait so far, to measure only what the model takes (`speed` column).
        waited, start = waited_so_far(), time.time()
        try:
            result = single_call.invoke(messages)
        except (ValidationError, LengthFinishReasonError, ContentFilterFinishReasonError) as error:
            # Three kinds of unusable reply: badly formed JSON (ValidationError), cut off for being too
            # long (LengthFinishReasonError) or blocked by the content filter (ContentFilterFinishReasonError).
            # The cost of such a try is lost: there is no message to read it from.
            format_errors += 1
            last_error = error
            print(f"{claim['claim_id']}: {type(error).__name__} on try {attempt}, asking again")
            continue
        seconds = time.time() - start - (waited_so_far() - waited)
        cost += call_cost([result["raw"]])  # even if the reply is no use, this call does have a cost
        if result["parsed"] is None:
            format_errors += 1  # the reply arrived, but it does not fit ClaimDecision
            last_error = result["parsing_error"]
            print(f"{claim['claim_id']}: unusable reply on try {attempt}, asking again")
            continue
        answer = result["parsed"].model_dump()
        break

    if answer is None:
        raise RuntimeError(f"{claim['claim_id']}: no usable reply after 3 tries ({type(last_error).__name__})") from last_error
    show_answer(claim["claim_id"], answer)
    return {**answer, "cost": cost, "seconds": round(seconds, 2), "format_errors": format_errors}


if __name__ == "__main__":
    run_experiment(
        decide,
        script=__file__,
        technique="Single call",
        kind="LLM",
        description="One call to the model, with Structured Outputs: no agent and no tools",
    )
