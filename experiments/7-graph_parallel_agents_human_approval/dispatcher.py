"""The dispatcher: a LangGraph graph that hands out the claims to several agents at once. It is the one of experiment 6, with two changes:

    list_claims                    the claims of the batch that are not done yet
      |
      |-- one Send per claim --> work_claim, work_claim...   it runs the graph of claim_graph.py, on the claim's own thread
      |                              |
      |                              |-- if it fails 3 times --> give_up   the claim is noted as failed, and the others go on
      |
    summary                        once, when all of them have finished or are waiting for a person

  1. A claim that needs a person stops on its own thread. For the dispatcher it is done: it leaves its place to the next one.
  2. Every step is saved. A claim that fails is not started again from the beginning, and a batch that was cut short can be finished.
"""

import operator
from datetime import datetime
from typing import Annotated, TypedDict

from langgraph.errors import NodeError
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, RetryPolicy, Send

from claim_graph import answer_from, build_claim_graph, is_cut_short, thread_config, work_until_done_or_waiting
from database import find_batch, find_batch_model, find_started_threads, only_one_program
from shared.colors import count_problem, show_field, style
from shared.model import measure_calls

# RETRIES: the two layers are the ones of experiment 6, and they are explained in its graph.py. What changes is the second one:
# there, RetryPolicy starts the claim again from the beginning. Here, work_claim finds the steps that are saved and goes on
# from the last one, so the calls to the model that went well are not made (or paid for) again.
# retry_on: without it, LangGraph does not try again after some errors, such as the RuntimeError of a model that gives no usable reply.
RETRY = RetryPolicy(retry_on=Exception, max_attempts=3, initial_interval=0.5, backoff_factor=2.0, jitter=True)


# What is measured while a claim is worked. In a batch that is continued it would be only a part, so it is left out.
MEASURES = ("seconds", "seconds_per_run", "replies_429", "attempts")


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
    """What a claim really took: from the start of its first attempt to the end of the last one, without the waits for our own limiter."""
    whole = datetime.fromisoformat(tries[-1]["finished"]) - datetime.fromisoformat(tries[0]["started"])
    return whole.total_seconds() - sum(attempt["waited"] for attempt in tries)


def build_dispatcher(claims, claim_worker, retry):
    """The graph for ONE batch, ready to run.

    claim_worker: takes a claim and returns the agent's answer.
    """
    # The attempts at each claim, with their times. They are not in the state because an attempt that fails returns nothing to the graph.
    attempts = {}

    def list_claims(state: Dispatch):
        """The claims to work now."""
        return {"claims": claims}

    def fan_out(state: Dispatch):
        """Hand out the claims: each Send runs work_claim once, with that claim as its input. With no claims, it goes straight to the summary."""
        return [Send("work_claim", claim) for claim in state["claims"]] or "summary"

    def work_claim(claim: dict):
        """Run the agent on one claim. If it raises an error, `retry` decides whether this function is run again."""
        attempt = {"started": now(), "error": ""}
        attempts.setdefault(claim["claim_id"], []).append(attempt)
        try:
            with measure_calls() as meter:
                answer = claim_worker(claim)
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
        """What the person in charge of the queue needs to know about the claims worked now."""
        results = state["results"]
        answered = [result for result in results if "error" not in result]
        tries = [attempt for result in results for attempt in result["attempts"]]
        times = [datetime.fromisoformat(attempt[when]) for attempt in tries for when in ("started", "finished")]
        return {"summary": {
            "claims": len(results),
            "failed": len(results) - len(answered),
            "retried": sum(len(result["attempts"]) > 1 for result in results),
            "replies_429": sum(attempt["replies_429"] for attempt in tries),
            "llm_cost": sum(result["cost"] for result in answered),
            "seconds": (max(times) - min(times)).total_seconds() if times else 0.0,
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


def find_done_answers(graph, threads, started):
    """The answers of the claims that need no more work: {claim_id: answer}. They have ended, or they are waiting for a person."""
    answers = {}
    for claim_id, thread_id in threads.items():
        if thread_id in started:
            snapshot = graph.get_state(thread_config(thread_id))
            if snapshot.values and not is_cut_short(snapshot):
                answers[claim_id] = answer_from(snapshot, thread_id)
    return answers


def why_not_resume(pool, batch_id, model):
    """Why a batch cannot be finished with this model, in words for the person who launches it. Empty if it can."""
    started_with = find_batch_model(pool, batch_id)
    if not started_with:
        return f"There is no batch {batch_id}"
    if started_with != model:
        return (
            f"Batch {batch_id} was started with {started_with}, and now the model is {model}. The scores would have the name of the second one, "
            "with the work of both.\nTo finish it, put its model first in the MODELS list of shared/settings.py"
        )
    return ""


def run_batch(pool, batch_id, claims, call_agent, call_decision, max_concurrency, retry=RETRY):
    """Work the claims of a saved batch, with at most `max_concurrency` at once. Only the ones that are not done yet are worked.

    So the same function starts a new batch and finishes one that was cut short. In a batch that is continued, the answers have no times:
    part of the work was done before, and nobody measured the time in between.
    Returns the answers of all the batch, done before or now ({claim_id: answer}), and the summary of the work done now.
    It raises BatchRunning if another program is working the batch.
    """
    threads = find_batch(pool, batch_id)
    if set(threads) != {claim["claim_id"] for claim in claims}:
        raise ValueError(f"Batch {batch_id} has {len(threads)} claims, and they are not the {len(claims)} that were given")
    with only_one_program(pool, batch_id):
        started = find_started_threads(pool, batch_id)
        done_before = find_done_answers(build_claim_graph(pool, call_agent, call_decision), threads, started)

        def claim_worker(claim):
            thread_id = threads[claim["claim_id"]]
            graph = build_claim_graph(pool, call_agent, call_decision)
            return answer_from(work_until_done_or_waiting(graph, claim, thread_id), thread_id)

        dispatcher = build_dispatcher([claim for claim in claims if claim["claim_id"] not in done_before], claim_worker, retry)
        # LangGraph passes this config on to the agents: that is why the whole batch is a single trace in LangSmith, with the name of run_name.
        state = dispatcher.invoke({}, {"max_concurrency": max_concurrency, "run_name": f"Batch {batch_id} with {max_concurrency} at once"})
    summary = {**state["summary"], "done_before": len(done_before), "continued": bool(started)}
    worked_now = {result["claim_id"]: {**result, "seconds_per_run": round(summary["seconds"], 2)} for result in state["results"]}
    answers = {**done_before, **worked_now}
    if summary["continued"]:
        answers = {claim_id: {**{name: value for name, value in answer.items() if name not in MEASURES}, "continued": True} for claim_id, answer in answers.items()}
    # These two are of the whole batch, done before or now. The rest of the summary is only about the work done now.
    summary["decisions"] = {name: sum(answer.get("decision") == name for answer in answers.values()) for name in ("approve", "decline", "refer")}
    summary["waiting_for_approval"] = sum(answer.get("waiting_for_approval", False) for answer in answers.values())
    return answers, summary


def show_summary(summary, max_concurrency):
    """Print the summary of the batch in words."""
    decisions = ", ".join(f"{count} {name}" for name, count in summary["decisions"].items())
    before = f" ({summary['done_before']} more were already done)" if summary["done_before"] else ""
    print(f"\n{style('The batch', 'title')}: {summary['claims']} claims worked now, with up to {max_concurrency} at once{before}\n")
    whole = ", in the whole batch" if summary["continued"] else ""
    show_field("Decisions", decisions + whole)
    show_field("Waiting", count_problem(summary["waiting_for_approval"], f"for a person's approval{whole}", "warning"))
    if not summary["claims"]:
        return  # nothing was worked now, so there is no time, cost or problems to show
    if not summary["continued"]:
        show_field("Time", f"{summary['seconds']:.0f} s. The same work one claim after another would be about {summary['seconds_one_by_one']:.0f} s")
    show_field("Cost", f"${summary['llm_cost']:.4f}, without the calls that failed")
    slowed, retried = count_problem(summary["replies_429"], "replies of '429 Too Many Requests'", "warning"), count_problem(summary["retried"], "claims tried again", "warning")
    show_field("Problems", f"{slowed}, {retried}, {count_problem(summary['failed'], 'claims failed')}")
