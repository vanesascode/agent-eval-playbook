"""Check what experiment 7 adds, which the scores cannot see: that a claim waiting for a person does not stop the batch, that a failure or
a crash does not repeat work already done, that a rejected claim is not paid, that nothing is paid twice, and that
no decision of a person is lost on its way to LangSmith (a made-up one: nothing is sent to the real one).

It uses the real graphs and the real database, with made-up answers in place of the model: it is free and calls no model.
At the end it deletes what it has saved.

Run it from experiments/:  uv run python 7-graph_parallel_agents_human_approval/check_batch.py
"""

import os
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from unittest.mock import patch

from langchain_core.messages import AIMessage, ToolMessage
from langgraph.checkpoint.postgres import PostgresSaver
from langsmith import tracing_context

sys.path.insert(0, str(Path(__file__).parents[1]))  # so that `shared` is found
from claim_graph import CannotReview, build_claim_graph, is_cut_short, is_waiting, review, thread_config, work_until_done_or_waiting  # noqa: E402
from database import (  # noqa: E402
    BatchRunning,
    delete_batch,
    find_batch,
    find_payments,
    is_batch_running,
    only_one_program,
    open_database,
    pay_once,
    save_batch,
    save_langsmith_rows,
    save_review_once,
)
from dispatcher import RETRY, run_batch, why_not_resume  # noqa: E402
from langsmith_notes import send_decisions  # noqa: E402
from shared.claims import DATASET_KEY, claims  # noqa: E402
from shared.colors import pass_or_fail  # noqa: E402

CLAIMS = claims[:5]  # any claims will do: the answers are made up
FIRST, SECOND, THIRD, FOURTH, FIFTH = [claim["claim_id"] for claim in CLAIMS]
CRASH = "--crash-here"  # how this script calls itself to be the program that crashes
CRASH_CODE = 42
FAST_RETRY = RETRY._replace(initial_interval=0.1)  # the real policy of dispatcher.py, with a shorter wait

# Two that need a person, one that is paid at once and two that are not paid.
DECISIONS = {FIRST: ("approve", 2500.0), SECOND: ("approve", 1000.0), THIRD: ("approve", 1000.01), FOURTH: ("refer", 0.0), FIFTH: ("decline", 0.0)}

results = []


def check(what, passed):
    """Note one result and print it."""
    results.append(passed)
    print(f"{pass_or_fail(passed)}  {what}", flush=True)


class MadeUpModel:
    """Made-up answers in place of the model's. It counts its calls, and how many there are at the same time.

    failures: how many times the decision of each claim fails before it works, for example {FIRST: 1}.
    """

    def __init__(self, failures=None):
        self.failures = dict(failures or {})
        self.agent_calls = 0
        self.decision_calls = []
        self.running = self.most_at_once = 0
        self.lock = threading.Lock()

    def call_agent(self, messages):
        with self.lock:
            self.agent_calls += 1
            self.running += 1
            self.most_at_once = max(self.most_at_once, self.running)
        time.sleep(0.3)
        with self.lock:
            self.running -= 1
        return AIMessage("I have decided", response_metadata={"token_usage": {"cost": 0.001}})

    def call_decision(self, messages, claim_id):
        self.decision_calls.append(claim_id)
        if self.failures.get(claim_id, 0) > 0:
            self.failures[claim_id] -= 1
            raise RuntimeError("made up")  # what shared/structured_decision.py raises if the model gives no usable reply
        decision, payout = DECISIONS[claim_id]
        return {"decision": decision, "payout": payout, "rationale": "Made up", "cost": 0.001, "format_errors": 0}


class MadeUpLangSmith:
    """It keeps the notes instead of sending them. down: it fails, as if there were no connection."""

    def __init__(self):
        self.notes, self.down = [], False

    def create_feedback(self, run_id, *, score, comment, **others):
        if self.down:
            raise ConnectionError("made up")
        self.notes.append((str(run_id), score, comment))


def wrong_policy_first(messages):
    """A model that writes the policy id wrong, and gives its answer when the tool tells it."""
    if isinstance(messages[-1], ToolMessage):
        return AIMessage("I have decided", response_metadata={"token_usage": {"cost": 0.001}})
    call = {"id": "1", "name": "calculate_payout", "args": {"policy_id": "NO-SUCH-POLICY", "benefit": "baggage", "lines": [{"description": "Bag", "amount": 100, "kind": "item"}]}}
    return AIMessage("", tool_calls=[call], response_metadata={"token_usage": {"cost": 0.001}})


def crash_on_fourth(messages, claim_id):
    """Stop the whole program at once, as a power cut would, when the fourth claim is half done."""
    if claim_id == FOURTH:
        os._exit(CRASH_CODE)
    return MadeUpModel().call_decision(messages, claim_id)


def must_not_be_called(*args):
    raise AssertionError("A step that was already saved has been run again")


def fail_to_save(thread_id, step):
    """Make the checkpoint of one step fail once, when the result of that step is already saved: as if the connection were cut between the two."""
    really_put, left = PostgresSaver.put, [1]

    def put(self, config, checkpoint, metadata, new_versions):
        if config["configurable"]["thread_id"] == thread_id and metadata["step"] == step and left:
            left.pop()
            raise ConnectionError("made up, while saving")
        return really_put(self, config, checkpoint, metadata, new_versions)

    return patch.object(PostgresSaver, "put", put)


def refused(*decision):
    """Whether review does not accept a decision."""
    try:
        review(*decision)
    except CannotReview:
        return True
    return False


def run(pool, batch_id, model, max_concurrency=5):
    return run_batch(pool, batch_id, CLAIMS, model.call_agent, model.call_decision, max_concurrency, FAST_RETRY)


def run_checks(pool, new_batch):
    print("1. A batch where two claims need a person")
    batch_id, model = new_batch(), MadeUpModel()
    answers, summary = run(pool, batch_id, model, max_concurrency=2)
    threads = find_batch(pool, batch_id)
    waiting = {claim_id for claim_id, answer in answers.items() if answer.get("waiting_for_approval")}
    check("the two over $1,000 wait, and the other three are finished all the same", waiting == {FIRST, THIRD} and len(answers) == 5 and summary["failed"] == 0)
    check("only the one of up to $1,000 is paid", set(find_payments(pool, batch_id)) == {threads[SECOND]})
    check("max_concurrency=2: there are never more than 2 at once", model.most_at_once == 2)

    print("\n2. A person decides (review in claim_graph.py). The graph knows nothing of the claim except what is in the database")
    graph = build_claim_graph(pool, must_not_be_called, must_not_be_called)
    check("a decision without a name is refused, and so is a rejection without a reason", refused(pool, graph, threads[FIRST], True, " ") and refused(pool, graph, threads[FIRST], False, "Dana"))
    review(pool, graph, threads[FIRST], True, "Dana")
    payment = find_payments(pool, batch_id).get(threads[FIRST])
    check("if they approve it, it is paid, with the right amount and their name", payment and (float(payment["amount"]), payment["approved_by"]) == (2500.0, "Dana"))
    check("the other claim is still waiting", is_waiting(graph.get_state(thread_config(threads[THIRD]))))
    review(pool, graph, threads[THIRD], False, "Dana", "The receipt is missing")
    rejected = graph.get_state(thread_config(threads[THIRD]))
    noted = (rejected.values["approved"], rejected.values["reviewed_by"], rejected.values["review_reason"])
    check("if they reject it, it ends without being paid, with their name and the reason", not rejected.next and threads[THIRD] not in find_payments(pool, batch_id) and noted == (False, "Dana", "The receipt is missing"))
    check("a claim that has ended, or that does not exist, cannot be decided", refused(pool, graph, threads[THIRD], True, "Eva") and refused(pool, graph, "no-such-claim", True, "Eva"))
    check("paying a claim again does nothing", not pay_once(pool, threads[FIRST], FIRST, 2500.0, "Dana") and len(find_payments(pool, batch_id)) == 2)

    print("\n3. A decision that fails once, and another that always fails")
    batch_id, model = new_batch(), MadeUpModel({FIRST: 1, FOURTH: 99})
    answers, summary = run(pool, batch_id, model)
    check("the first is answered on its second attempt, and the other fails after 3", len(answers[FIRST]["attempts"]) == 2 and "error" in answers[FOURTH] and len(answers[FOURTH]["attempts"]) == 3)
    check("the other claims are not lost", summary["failed"] == 1 and len(answers) == 5)
    check("the step before the failure is not repeated: 5 calls to the agent for 5 claims", model.agent_calls == 5)

    print("\n4. The connection is cut while a step is being saved")
    for claim_id, step, name in [(FIFTH, 1, "agent"), (SECOND, 2, "decide")]:
        batch_id, model = new_batch(), MadeUpModel()
        with fail_to_save(find_batch(pool, batch_id)[claim_id], step):
            answers, _ = run(pool, batch_id, model)
        paid = find_batch(pool, batch_id)[SECOND] in find_payments(pool, batch_id)
        check(f"after the {name} step: the claim is finished on the second attempt, without repeating the step", len(answers[claim_id].get("attempts", [])) == 2 and answers[claim_id].get("decision") == DECISIONS[claim_id][0] and paid and model.agent_calls == 5)

    print("\n5. A crash in the middle of a batch")
    # Another program works the claims one by one, and dies in the decision of the fourth. The fifth has not been started.
    batch_id = new_batch()
    code = subprocess.run([sys.executable, __file__, CRASH, batch_id, "--dataset", DATASET_KEY]).returncode
    model = MadeUpModel()
    answers, summary = run(pool, batch_id, model)
    check("the batch is finished: the three claims done before are not worked again", code == CRASH_CODE and summary["done_before"] == 3 and sorted(model.decision_calls) == sorted([FOURTH, FIFTH]))
    check("the claim that was half done goes on from its last step: the agent is only called for the fifth", model.agent_calls == 1)
    check("the answers of the whole batch are there", {claim_id: (answer["decision"], answer["payout"]) for claim_id, answer in answers.items()} == DECISIONS)
    check("the answers have no times, because they would only be a part", not any("seconds" in answer or "attempts" in answer for answer in answers.values()))
    try:
        run_batch(pool, batch_id, CLAIMS[:2], must_not_be_called, must_not_be_called, 5)
        other_claims_refused = False
    except ValueError:
        other_claims_refused = True
    check("it cannot be finished with other claims", other_claims_refused)
    model = MadeUpModel()
    _, summary = run(pool, batch_id, model)
    check("finishing it again does nothing, and the summary still has the decisions of the whole batch", summary["decisions"] == {"approve": 3, "decline": 1, "refer": 1} and summary["waiting_for_approval"] == 2 and summary["claims"] == 0 and summary["done_before"] == 5 and model.agent_calls == 0)

    print("\n6. The payment fails right after the person approves it")
    thread_id = find_batch(pool, batch_id)[FIRST]
    with patch("claim_graph.pay_once", side_effect=ConnectionError("made up")):
        try:
            review(pool, graph, thread_id, True, "Dana")
        except ConnectionError:
            pass
    check("the claim is left half done, not paid and not waiting", is_cut_short(graph.get_state(thread_config(thread_id))) and thread_id not in find_payments(pool, batch_id))
    check("nobody can reject it now: it is already approved", refused(pool, graph, thread_id, False, "Eva", "Fraud"))
    work_until_done_or_waiting(graph, CLAIMS[0], thread_id)
    check("it can be finished without another approval", find_payments(pool, batch_id).get(thread_id, {}).get("approved_by") == "Dana")

    print("\n7. Two people decide the opposite at the same moment")
    thread_id = find_batch(pool, batch_id)[THIRD]
    save_review_once(pool, thread_id, False, "Eva", "Fraud")  # Eva's decision gets in while Dana's is on its way
    stands = review(pool, graph, thread_id, True, "Dana")
    state = graph.get_state(thread_config(thread_id)).values
    check("the first one counts: Dana is told that Eva rejected it, and it is not paid", (stands["approved"], stands["reviewed_by"]) == (False, "Eva") and state["reviewed_by"] == "Eva" and thread_id not in find_payments(pool, batch_id))

    print("\n8. What cannot be resumed")
    check("a batch is not finished with another model, nor one that does not exist", not why_not_resume(pool, batch_id, "made-up model") and "started with" in why_not_resume(pool, batch_id, "another") and "no batch" in why_not_resume(pool, "no-such-batch", "another"))
    with only_one_program(pool, batch_id):
        try:
            run(pool, batch_id, MadeUpModel())
            second_refused = False
        except BatchRunning:
            second_refused = True
        running = is_batch_running(pool, batch_id)
    check("two programs cannot work the same batch at once, and it is free again afterwards", second_refused and running and not is_batch_running(pool, batch_id))

    print("\n9. The model writes the policy id wrong")
    thread_id = find_batch(pool, new_batch())[FOURTH]
    end = work_until_done_or_waiting(build_claim_graph(pool, wrong_policy_first, MadeUpModel().call_decision), CLAIMS[3], thread_id)
    told = [message.content for message in end.values["messages"] if isinstance(message, ToolMessage)]
    check("it is told, and the claim is finished", len(told) == 1 and "NO-SUCH-POLICY" in told[0] and end.values["decision"] == "refer")

    print("\n10. The decisions in LangSmith (a made-up one). In this batch, Dana approved one claim and Eva rejected another")
    langsmith, threads = MadeUpLangSmith(), find_batch(pool, batch_id)
    first_run, second_run, third_run = (str(uuid.uuid4()) for _ in range(3))
    send_decisions(pool, langsmith, threads.values())
    check("if the batch is not scored yet, nothing is sent", langsmith.notes == [])
    save_langsmith_rows(pool, [(first_run, uuid.uuid4(), threads[FIRST]), (second_run, uuid.uuid4(), threads[THIRD])])
    langsmith.down = True
    left = send_decisions(pool, langsmith, threads.values())
    langsmith.down = False
    send_decisions(pool, langsmith, threads.values())
    check("once it is scored they are sent, also if LangSmith failed the first time", left == 2 and langsmith.notes == [(first_run, 1, "Dana"), (second_run, 0, "Eva: Fraud")])
    send_decisions(pool, langsmith, threads.values())
    check("they are not sent twice", len(langsmith.notes) == 2)
    save_langsmith_rows(pool, [(third_run, uuid.uuid4(), threads[FIRST])])
    send_decisions(pool, langsmith, threads.values())
    check("if the batch is scored again, the new row has the decision too", langsmith.notes[2:] == [(third_run, 1, "Dana")])


def main():
    # tracing_context: this is not an experiment, so nothing is sent to LangSmith.
    with open_database() as pool, tracing_context(enabled=False):
        if sys.argv[1:2] == [CRASH]:
            run_batch(pool, sys.argv[2], CLAIMS, MadeUpModel().call_agent, crash_on_fourth, max_concurrency=1)
            return
        if sys.argv[1:]:
            raise SystemExit("This script takes no arguments")
        batches = []

        def new_batch():
            batches.append(f"check-{uuid.uuid4().hex[:8]}")
            save_batch(pool, batches[-1], [claim["claim_id"] for claim in CLAIMS], "made-up model")
            return batches[-1]

        try:
            run_checks(pool, new_batch)
        finally:
            for batch_id in batches:
                delete_batch(pool, batch_id)
    print(f"\n{sum(results)} of {len(results)} checks passed")
    if not all(results):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
