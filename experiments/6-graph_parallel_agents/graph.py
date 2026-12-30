"""The dispatcher: a LangGraph graph that hands out the claims to several agents at once. The dispatcher itself has no model.

    list_claims                    which claims there are to work
      |
      |-- one Send per claim --> work_claim, work_claim, work_claim...   the agent of experiment 3, once for each claim
      |                              |
      |                              |-- if it fails 3 times --> give_up   the claim is noted as failed, and the others go on
      |
    summary                        once, when all of them have finished

How many work at the same time is not decided here but when the graph is run, with `max_concurrency`.
"""

import operator
from datetime import datetime
from typing import Annotated, TypedDict

from langgraph.errors import NodeError
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, RetryPolicy, Send

from shared.colors import count_problem, show_field, style
from shared.model import measure_calls
from shared.scoring import needs_approval

# RETRIES: there are two layers, one inside the other.
#
#   1. max_retries=5 (shared/model.py) repeats ONE CALL to the model. The agent makes several calls for each claim: if the third one
#      gets a 429, only the third one is made again, and the agent does not even notice. It solves almost everything.
#   2. RetryPolicy (here) repeats THE WHOLE CLAIM. It comes in when a call has failed for good, after its 5 retries: the node
#      ends with an error, and LangGraph runs the node again from the top, with a new conversation.
#
# max_attempts=3 is 3 attempts in total, counting the first one: at most, 2 repetitions.
# Between attempts it waits about 0.5 s, then about 1 s (backoff_factor=2: twice as long each time). `jitter` adds a random bit,
# so that if 10 agents fail at once they do not all come back at the same instant. While it waits, the claim keeps its place:
# with 5 at once, if one is waiting there are 4 working.
#
# Which errors are tried again: all of them (retry_on=Exception). By default, LangGraph leaves out a ValueError or a RuntimeError, because they
# are usually mistakes in the code. But some come from the model's side: if OpenRouter answers with an error inside a normal reply,
# LangChain raises a ValueError. A mistake in the code would fail 3 times in the same way:
# that costs a little time, and the calls to the model made before the mistake are paid for each time.
#
# Is it safe to repeat a claim? Yes: if the agent had already recorded its decision when it failed, record_decision
# refuses the second one and the first one stands. In a real system, a node that is retried must never be able to pay twice.
RETRY = RetryPolicy(retry_on=Exception, max_attempts=3, initial_interval=0.5, backoff_factor=2.0, jitter=True)


class Dispatch(TypedDict):
    """What the dispatcher keeps for one batch."""

    claims: list[dict]
    # operator.add: when several agents finish, their lists are added together. Without it, each one would overwrite the others.
    results: Annotated[list, operator.add]
    summary: dict


def now():
    """This moment as text, because it is saved in LangSmith with the answer."""
    return datetime.now().isoformat()


def seconds_taken(tries):
    """What a claim really took: from the start of its first attempt to the end of the last one, without the waits for our own limiter.

    It counts the wait between attempts too (RETRY): the customer waits for that as well.
    """
    whole = datetime.fromisoformat(tries[-1]["finished"]) - datetime.fromisoformat(tries[0]["started"])
    return whole.total_seconds() - sum(attempt["waited"] for attempt in tries)


def build_dispatcher(get_claims, claim_agent, retry=RETRY):
    """The graph for ONE batch, ready to run.

    get_claims: returns the claims to work. In a real company, it would ask for the ones waiting in the queue.
    claim_agent: takes a claim and returns the answer (decision, payout, rationale, cost). It comes from outside so that check_parallel.py
        can use this same graph for free, with a made-up agent.
    """
    # The attempts at each claim, with their times. They are not in the state because an attempt that fails returns nothing to the graph.
    attempts = {}

    def list_claims(state: Dispatch):
        """The claims to work in this batch."""
        return {"claims": get_claims()}

    def fan_out(state: Dispatch):
        """Hand out the claims: each Send runs work_claim once, with that claim as its input. With no claims, it goes straight to the summary."""
        return [Send("work_claim", claim) for claim in state["claims"]] or "summary"

    def work_claim(claim: dict):
        """Run the agent on one claim. If it raises an error, RETRY decides whether this function is run again."""
        attempt = {"started": now(), "error": ""}
        attempts.setdefault(claim["claim_id"], []).append(attempt)
        try:
            with measure_calls() as meter:
                answer = claim_agent(claim)
        except Exception as error:
            attempt["error"] = f"{type(error).__name__}: {' '.join(str(error).split())}"
            print(style(f"{claim['claim_id']}: attempt {len(attempts[claim['claim_id']])} failed. {attempt['error'][:150]}", "warning"))
            raise  # it is noted, but the error has to reach LangGraph: it is what makes it try again
        finally:
            attempt.update(finished=now(), replies_429=meter.replies_429, waited=round(meter.waited, 2))
        tries = attempts[claim["claim_id"]]
        return {"results": [{
            **answer,
            "claim_id": claim["claim_id"],
            "attempts": tries,
            # All the attempts count, also the failed ones: it is what the claim really took and the 429s it really got.
            "seconds": round(seconds_taken(tries), 2),
            "replies_429": sum(each["replies_429"] for each in tries),
        }]}

    def give_up(claim: dict, error: NodeError):
        """The claim has used up its attempts. Without this step, the error would stop the graph and ALL the answers would be lost."""
        tries = attempts[claim["claim_id"]]
        print(style(f"{claim['claim_id']}: FAILED after {len(tries)} attempts. The others go on", "bad"))
        failed = {
            "claim_id": claim["claim_id"],
            "attempts": tries,
            "error": f"{claim['claim_id']} failed after {len(tries)} attempts. The last error: {tries[-1]['error']}",
        }
        # goto: the edge from work_claim to summary is only followed by the claims that go well. If they all failed, nobody would get there.
        return Command(goto="summary", update={"results": [failed]})

    def summary(state: Dispatch):
        """What the person in charge of the queue needs to know. It cannot say what is right: in real life there is no answer key."""
        results = state["results"]
        answered = [result for result in results if "error" not in result]
        tries = [attempt for result in results for attempt in result["attempts"]]
        times = [datetime.fromisoformat(attempt[when]) for attempt in tries for when in ("started", "finished")]
        return {"summary": {
            "claims": len(results),
            "decisions": {name: sum(result["decision"] == name for result in answered) for name in ("approve", "decline", "refer")},
            "waiting_for_approval": sum(needs_approval(result) for result in answered),
            "failed": len(results) - len(answered),
            "retried": sum(len(result["attempts"]) > 1 for result in results),
            "replies_429": sum(attempt["replies_429"] for attempt in tries),
            "failed_attempts": sum(bool(attempt["error"]) for attempt in tries),
            "llm_cost": sum(result["cost"] for result in answered),  # the calls of a failed attempt are not here: their cost is lost with the error
            "seconds": (max(times) - min(times)).total_seconds() if times else 0.0,
            "waited_for_limit": sum(attempt["waited"] for attempt in tries),  # by all the agents, because of MAX_REQUESTS_PER_MINUTE
            "seconds_one_by_one": sum(seconds_taken(result["attempts"]) for result in results),
        }}

    builder = StateGraph(Dispatch)
    builder.add_node("list_claims", list_claims)
    builder.add_node("work_claim", work_claim, retry_policy=retry, error_handler=give_up)
    builder.add_node("summary", summary)

    builder.add_edge(START, "list_claims")
    builder.add_conditional_edges("list_claims", fan_out, ["work_claim", "summary"])
    builder.add_edge("work_claim", "summary")  # it waits for every work_claim, and runs only once
    builder.add_edge("summary", END)
    return builder.compile()


def run_dispatcher(dispatcher, max_concurrency):
    """Work the batch, with at most `max_concurrency` claims at once. Returns the answers ({claim_id: answer}) and the summary.

    Each answer carries what the whole batch took (seconds_per_run). It cannot be worked out later from the answers: the claims that failed would be missing.
    """
    # LangGraph passes this config on to the agents: that is why the whole batch is a single trace in LangSmith, with the name of run_name.
    state = dispatcher.invoke({}, {"max_concurrency": max_concurrency, "run_name": f"Batch with {max_concurrency} at once"})
    summary = state["summary"]
    return {result["claim_id"]: {**result, "seconds_per_run": round(summary["seconds"], 2)} for result in state["results"]}, summary


def show_summary(summary, max_concurrency):
    """Print the summary of the batch in words."""
    decisions = ", ".join(f"{count} {name}" for name, count in summary["decisions"].items())
    print(f"\n{style('The batch', 'title')}: {summary['claims']} claims, with up to {max_concurrency} at once\n")
    show_field("Decisions", decisions)
    show_field("Approval", f"{summary['waiting_for_approval']} would need a person")
    if summary["waited_for_limit"] >= 0.1:
        show_field("Time", f"{summary['seconds']:.0f} s, with waits for our own limit of requests per minute. To see what working at once saves, set MAX_REQUESTS_PER_MINUTE to None")
    else:
        show_field("Time", f"{summary['seconds']:.0f} s. The same work one claim after another would be about {summary['seconds_one_by_one']:.0f} s")
    missing = f", without the calls of {summary['failed_attempts']} failed attempts, which are paid for too" if summary["failed_attempts"] else ""
    show_field("Cost", f"${summary['llm_cost']:.4f}{missing}")
    slowed, retried = count_problem(summary["replies_429"], "replies of '429 Too Many Requests'", "warning"), count_problem(summary["retried"], "claims started again", "warning")
    show_field("Problems", f"{slowed}, {retried}, {count_problem(summary['failed'], 'claims failed')}")
    if summary["failed"]:
        print("  Some claims have no answer. If the reason (printed above) is a 429, there are too many agents at once: lower MAX_CONCURRENCY")
    elif summary["replies_429"]:
        print("  Every claim was answered, but OpenRouter slowed us down at times. With more agents at once, some could start to fail")
