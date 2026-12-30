"""Check what experiment 5 adds, which the scores cannot see: that it stops when it should, survives a crash and never pays twice.

It uses the real graph and the real database, with made-up answers in place of the model: it is free and calls no model.
At the end it deletes what it has saved.

Run it from experiments/:  uv run python 5-graph_agent_human_approval/check_durability.py
"""

import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

from langchain_core.messages import AIMessage
from langgraph.checkpoint.postgres import PostgresSaver
from langsmith import tracing_context

sys.path.insert(0, str(Path(__file__).parents[1]))  # so that `shared` is found
from database import delete_thread, find_payments, find_unpaid_threads, find_waiting_threads, open_database, pay_once, show_database  # noqa: E402
from graph import approve, build_graph, carry_on, new_thread_id, show_graph, start, thread_config  # noqa: E402
from shared.claims import claims  # noqa: E402
from shared.colors import pass_or_fail  # noqa: E402
from show_checkpoints import payment_was_cut_short  # noqa: E402

CLAIM = claims[0]  # any claim will do: the answers are made up
CRASH = "--crash-here"  # how this script calls itself to be the program that crashes
CRASH_CODE = 42

results = []


def check(what, passed):
    """Note one result and print it."""
    results.append(passed)
    print(f"{pass_or_fail(passed)}  {what}", flush=True)


def fake_agent(messages):
    return AIMessage("I have decided")


def fake_decision(decision, payout):
    """A made-up answer in place of the model's."""
    return lambda messages, claim_id: {"decision": decision, "payout": payout, "rationale": "Made up", "cost": 0.0, "format_errors": 0}


def must_not_be_called(*args):
    raise AssertionError("A step that was already saved has been run again")


def crash(*args):
    """Stop the whole program at once, as a power cut would. Nothing is closed or saved on the way out."""
    os._exit(CRASH_CODE)


def fail_to_save(thread_id, step):
    """Make the checkpoint of one step fail once, when the result of that step is already saved: as if the connection were cut between the two."""
    really_put, left = PostgresSaver.put, [1]

    def put(self, config, checkpoint, metadata, new_versions):
        if config["configurable"]["thread_id"] == thread_id and metadata["step"] == step and left:
            left.pop()
            raise ConnectionError("made up, while saving")
        return really_put(self, config, checkpoint, metadata, new_versions)

    return patch.object(PostgresSaver, "put", put)


def cut_while_saving(thread_id, step, work):
    """Do some work on a claim, with the connection cut in the middle of saving that step."""
    with fail_to_save(thread_id, step):
        try:
            work()
        except ConnectionError:
            pass


def run_checks(pool, new_thread):
    print("1. The path after the decision (after_decide in graph.py), with made-up decisions")
    for decision, payout, stops, paid in [
        ("approve", 1000.00, False, True),
        ("approve", 1000.01, True, False),
        ("refer", 0.0, False, False),
        ("decline", 0.0, False, False),
    ]:
        thread = new_thread()
        state = start(build_graph(pool, fake_agent, fake_decision(decision, payout)), CLAIM, thread)
        what = f"{decision} ${payout:,.2f}: it {'stops for a person' if stops else 'does not stop'} and {'is paid' if paid else 'nothing is paid'}"
        check(what, ("__interrupt__" in state) == stops and bool(find_payments(pool, thread)) == paid)

    print("\n2. A crash in the middle of the work (the checkpoints in the database)")
    # Another program starts the claim and dies in the decide step.
    thread = new_thread()
    code = subprocess.run([sys.executable, __file__, CRASH, thread]).returncode
    # Its first step was saved, so this program must go on without calling the agent again.
    after_crash = build_graph(pool, must_not_be_called, fake_decision("approve", 2500.0))
    check("after a crash, the claim is in the database, at the step that was cut short", code == CRASH_CODE and after_crash.get_state(thread_config(thread)).next == ("decide",))
    state = carry_on(after_crash, thread)
    check("it goes on from there, without repeating the steps already done", state["decision"] == "approve" and "__interrupt__" in state)

    print("\n3. A person's approval (approval and pay in graph.py)")
    # It comes later, with a graph that knows nothing of the claim except what is in the database.
    approve(build_graph(pool, must_not_be_called, must_not_be_called), thread, "Dana")
    payments = find_payments(pool, thread)
    check("when a person approves it, it is paid, with the right amount and their name", [(float(p["amount"]), p["approved_by"]) for p in payments] == [(2500.0, "Dana")])

    # The payment fails right after the approval. The approval is saved, so it must not be asked for again.
    cut_short = new_thread()
    start(build_graph(pool, fake_agent, fake_decision("approve", 1500.0)), CLAIM, cut_short)
    no_model = build_graph(pool, must_not_be_called, must_not_be_called)
    with patch("graph.pay_once", side_effect=ConnectionError("made up")):
        try:
            approve(no_model, cut_short, "Dana")
        except ConnectionError:
            pass
    check("if the payment fails after the approval, the claim is found as not paid", cut_short in find_unpaid_threads(pool, limit=1000) and not find_payments(pool, cut_short))
    carry_on(no_model, cut_short)
    payments = find_payments(pool, cut_short)
    paid_right = [(float(p["amount"]), p["approved_by"]) for p in payments] == [(1500.0, "Dana")]
    check("it can be finished, without another approval, and it is no longer on that list", paid_right and cut_short not in find_unpaid_threads(pool, limit=1000))

    print("\n4. Never paying twice (pay_once in database.py)")
    paid_again = pay_once(pool, thread, CLAIM["claim_id"], 2500.0, "Dana")
    check("paying it again does nothing", not paid_again and len(find_payments(pool, thread)) == 1)

    print("\n5. The connection is cut while a step is being saved")
    def lists(thread_id):
        """In which lists of show_checkpoints.py the claim is, and whether --finish accepts it."""
        return thread_id in find_waiting_threads(pool, limit=1000), thread_id in find_unpaid_threads(pool, limit=1000), payment_was_cut_short(no_model.get_state(thread_config(thread_id)))

    model = build_graph(pool, fake_agent, fake_decision("approve", 1500.0))
    approved = new_thread()
    start(model, CLAIM, approved)
    cut_while_saving(approved, 3, lambda: approve(no_model, approved, "Dana"))
    check("after the approval: the claim is not waiting any more, and it is found as not paid", lists(approved) == (False, True, True))
    carry_on(no_model, approved)
    check("it can be finished, with the approval that was already given", [p["approved_by"] for p in find_payments(pool, approved)] == ["Dana"] and lists(approved) == (False, False, False))

    decided = new_thread()
    cut_while_saving(decided, 2, lambda: start(model, CLAIM, decided))
    found = lists(decided) == (False, True, True)
    carry_on(no_model, decided)
    check("after the decision: the claim is found, and when it is finished it waits for a person", found and lists(decided) == (True, False, False) and not find_payments(pool, decided))

    paid = new_thread()
    cut_while_saving(paid, 3, lambda: start(build_graph(pool, fake_agent, fake_decision("approve", 500.0)), CLAIM, paid))
    check("after the payment: it is not in the list of claims without paying", len(find_payments(pool, paid)) == 1 and not lists(paid)[1])


def main():
    # tracing_context: this is not an experiment, so nothing is sent to LangSmith.
    with open_database() as pool, tracing_context(enabled=False):
        if sys.argv[1:2] == [CRASH]:
            start(build_graph(pool, fake_agent, crash), CLAIM, sys.argv[2])
            return
        if sys.argv[1:]:
            raise SystemExit("This script takes no arguments")
        show_database(pool)
        show_graph(build_graph(pool, must_not_be_called, must_not_be_called))
        threads = []

        def new_thread():
            threads.append(new_thread_id("CHECK"))
            return threads[-1]

        try:
            run_checks(pool, new_thread)
        finally:
            for thread in threads:
                delete_thread(pool, thread)
    print(f"\n{sum(results)} of {len(results)} checks passed")
    if not all(results):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
