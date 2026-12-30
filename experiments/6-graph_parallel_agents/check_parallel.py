"""Check what experiment 6 adds, which the scores cannot see: that it respects the maximum at once, tries again and does not lose the batch.

It uses the real graph with a made-up agent, which only waits a little. It is free: it calls no model and sends nothing to LangSmith.

Run it from experiments/:  uv run python 6-graph_parallel_agents/check_parallel.py
To see the timeline of the example too, in the browser:  add --plot
"""

import sys
import time
from datetime import datetime
from pathlib import Path

import httpx
from langsmith import tracing_context
from openai import RateLimitError

sys.path.insert(0, str(Path(__file__).parents[1]))  # so that `shared` is found
from graph import RETRY, build_dispatcher, run_dispatcher, show_summary  # noqa: E402
from shared.colors import pass_or_fail  # noqa: E402
from shared.model import note_reply, note_wait  # noqa: E402
from shared.reports import most_at_once, show_timeline, timeline_rows  # noqa: E402
from shared.scoring import run_scores, score_table  # noqa: E402

CLAIMS = [{"claim_id": f"CLM-{number}"} for number in range(1, 11)]
SECONDS = 0.4  # what the made-up agent takes on each claim
FAST_RETRY = RETRY._replace(initial_interval=0.1)  # the real policy of graph.py, with a shorter wait

results = []


def check(what, passed):
    """Note one result and print it."""
    results.append(passed)
    print(f"{pass_or_fail(passed)}  {what}", flush=True)


def make_agent(failures=None):
    """A made-up agent. failures: how many times each claim fails with a 429 before it works, for example {"CLM-3": 1}."""
    left = dict(failures or {})

    def agent(claim):
        time.sleep(SECONDS)
        if left.get(claim["claim_id"], 0) > 0:
            left[claim["claim_id"]] -= 1
            reply = httpx.Response(429, request=httpx.Request("POST", "http://made.up"))
            note_reply(reply)  # what the real model's connection does with each reply
            raise RateLimitError("429 Too Many Requests", response=reply, body=None)
        return {"decision": "approve", "payout": 100.0, "rationale": "Made up", "cost": 0.001}

    return agent


def run(max_concurrency, agent, claims=CLAIMS):
    return run_dispatcher(build_dispatcher(lambda: claims, agent, FAST_RETRY), max_concurrency)


def run_checks():
    print("1. How many at once")
    for maximum in (1, 5, 10):
        answers, summary = run(maximum, make_agent())
        most = most_at_once(timeline_rows(answers))
        check(f"max_concurrency={maximum}: {most} at once at most, {summary['seconds']:.1f} s for the {len(CLAIMS)} claims", most == maximum)

    print("\n2. A claim that gets a 429 once, and another that always gets it")
    answers, summary = run(5, make_agent({"CLM-3": 1, "CLM-7": 99}))
    check("CLM-3 is answered on its second attempt", "error" not in answers["CLM-3"] and len(answers["CLM-3"]["attempts"]) == 2)
    check("CLM-7 fails after 3 attempts, and says why", len(answers["CLM-7"]["attempts"]) == 3 and "429" in answers["CLM-7"].get("error", ""))
    check("The other claims are not lost", sum("error" not in answer for answer in answers.values()) == len(CLAIMS) - 1)
    check("The summary counts 4 replies of 429, 2 claims started again and 1 failed", (summary["replies_429"], summary["retried"], summary["failed"]) == (4, 2, 1))
    show_summary(summary, 5)

    failed_once = []

    def agent_with_a_bad_reply(claim):
        if claim["claim_id"] == "CLM-3" and not failed_once:
            failed_once.append(True)
            raise ValueError("made up")  # what LangChain raises if OpenRouter's reply has an error inside
        return make_agent()(claim)

    others, _ = run(10, agent_with_a_bad_reply)
    check("A reply with an error inside is tried again too, not only a 429", "error" not in others["CLM-3"] and len(others["CLM-3"]["attempts"]) == 2)

    print("\n3. The scores of time")
    # The handler's made-up answers: all approved but the first one.
    expected = {claim_id: {"decision": "decline" if claim_id == "CLM-1" else "approve", "payout": 0.0 if claim_id == "CLM-1" else 100.0} for claim_id in answers}
    scores = run_scores(score_table([(claim_id, answer, expected[claim_id]) for claim_id, answer in answers.items() if "error" not in answer]))
    check("seconds_per_run is the time of the whole batch, also counting CLM-7, which failed", abs(scores["seconds_per_run"] - summary["seconds"]) < 0.01)
    check("seconds_per_run is less than the sum of the claims", scores["seconds_per_run"] < scores["seconds_per_claim"] * (len(CLAIMS) - 1))
    check("slowest_claim is CLM-3, which needed two attempts", scores["slowest_claim"] == answers["CLM-3"]["seconds"] and scores["retried_claims"] == 1)

    first, second = answers["CLM-3"]["attempts"]
    really_took = (datetime.fromisoformat(second["finished"]) - datetime.fromisoformat(first["started"])).total_seconds()
    check("The time of CLM-3 also counts the wait between its two attempts", abs(answers["CLM-3"]["seconds"] - really_took) < 0.02)

    def agent_that_waits(claim):
        time.sleep(SECONDS)
        note_wait(SECONDS)  # as if our limiter had made it wait all that time
        return make_agent()(claim)

    waiting, _ = run(10, agent_that_waits)
    check("Each claim takes away its own wait for the limiter, not that of the others", all(abs(answer["seconds"] - SECONDS) < 0.2 for answer in waiting.values()))

    print("\n4. When there is nothing to score")
    all_failed, summary = run(10, make_agent({claim["claim_id"]: 99 for claim in CLAIMS}))
    check("If every claim fails, the summary comes out all the same", summary["failed"] == len(CLAIMS) and all("error" in answer for answer in all_failed.values()))
    nothing, summary = run(5, make_agent(), claims=[])
    check("With no claims to work, it ends without an error", nothing == {} and summary["claims"] == 0)
    return answers


if __name__ == "__main__":
    with tracing_context(enabled=False):
        example = run_checks()
    if "--plot" in sys.argv:
        show_timeline(example, "Example with a made-up agent (MAX_CONCURRENCY = 5)")
    print(f"\n{sum(results)} of {len(results)} checks passed")
    raise SystemExit(0 if all(results) else 1)
