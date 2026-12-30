"""See what experiment 5 has saved in the database, and approve the claims that are waiting. It is free: no model is called.

From experiments/:

    uv run python 5-graph_agent_human_approval/show_checkpoints.py                                      the claims that are waiting
    uv run python 5-graph_agent_human_approval/show_checkpoints.py CLM-1317-3fa9c2d1                    every step saved of one claim
    uv run python 5-graph_agent_human_approval/show_checkpoints.py CLM-1317-3fa9c2d1 --approve "Dana"   approve it: it is paid
    uv run python 5-graph_agent_human_approval/show_checkpoints.py CLM-1317-3fa9c2d1 --finish           pay it, if the payment was cut short

Approving and paying are two steps. If the program is cut short between them, the approval is saved but the claim is not paid:
the list shows it apart, and --finish pays it, without asking for another approval.

A payment is only a row in the payments table. It does not change the scores of the experiment.
"""

import argparse
import sys
from pathlib import Path

import psycopg
from langsmith import tracing_context

sys.path.insert(0, str(Path(__file__).parents[1]))  # so that `shared` is found
import shared.settings  # noqa: E402, F401  (it loads .env)
from database import find_payments, find_unpaid_threads, find_waiting_threads, open_database  # noqa: E402
from graph import approve, build_graph, carry_on, thread_config  # noqa: E402
from shared.scoring import needs_approval  # noqa: E402

LIMIT = 50


def no_model(*args):
    raise RuntimeError("This script does not call the model")


def payment_was_cut_short(state):
    """Whether the agent approved the claim, nobody is being waited for, and there is still something to do: the payment never got there."""
    # Why `tasks` and not `next`: if the program is cut short while a step is being saved, `next` is empty, as if the claim had
    # finished, but `tasks` still has the step.
    return bool(state.tasks) and not state.interrupts and state.values.get("decision") == "approve" and state.values["payout"] > 0


def unpaid_reason(state):
    """Why a claim whose payment was cut short is not paid."""
    approved_by = state.values.get("approved_by")
    if approved_by:
        return f"approved by {approved_by}, but the payment was cut short"
    if needs_approval(state.values):
        return "it was cut short before asking a person for the approval"
    return "it needs no approval, but the payment was cut short"


def show_unpaid(graph, pool):
    """Print the claims that should be paid and are not, if there are any: nobody would notice them otherwise."""
    threads = find_unpaid_threads(pool, LIMIT)
    if not threads:
        return
    print(f"NOT PAID, and they should be ({len(threads)}{', only the latest' if len(threads) == LIMIT else ''}):\n")
    for thread_id in threads:
        state = graph.get_state(thread_config(thread_id))
        print(f"{thread_id}   ${state.values['payout']:,.2f}   {unpaid_reason(state)}")
    print(f"\nTo finish one: add its name and --finish, for example: {threads[0]} --finish\n")


def show_waiting(graph, pool):
    """Print the claims that are waiting for a person, the latest first."""
    threads = find_waiting_threads(pool, LIMIT)
    if not threads:
        print("No claim is waiting for approval")
        return
    print(f"Waiting for a person's approval ({len(threads)}{', only the latest' if len(threads) == LIMIT else ''}):\n")
    for thread_id in threads:
        state = graph.get_state(thread_config(thread_id))
        print(f"{thread_id}   ${state.values['payout']:,.2f}   since {state.created_at[:16].replace('T', ' ')} UTC")
        print(f"    {state.values['rationale']}")
    print(f'\nTo approve one: add its name and --approve "your name", for example: {threads[0]} --approve "Dana"')


def show_steps(graph, pool, thread_id):
    """Print every checkpoint of a claim, in order, and how it ended."""
    history = list(graph.get_state_history(thread_config(thread_id)))[::-1]
    print(f"{thread_id}: {len(history)} checkpoints\n")
    for snapshot in history:
        following = ", ".join(snapshot.next) or "nothing, it has finished"
        print(f"step {snapshot.metadata['step']:>2}   {snapshot.created_at[11:19]}   next: {following}")
    values = history[-1].values
    if "decision" in values:
        print(f"\nDecision: {values['decision']} ${values['payout']:,.2f}\n{values['rationale']}")
    else:
        print("\nIt has no decision: the run was cut short")
    payments = find_payments(pool, thread_id)
    if payments:
        approved = f", approved by {payments[0]['approved_by']}" if payments[0]["approved_by"] else ", no approval needed"
        print(f"Paid ${payments[0]['amount']:,.2f}{approved}")
    elif history[-1].interrupts:
        print("Not paid: it is waiting for a person's approval")
    elif payment_was_cut_short(history[-1]):
        print(f"NOT PAID: {unpaid_reason(history[-1])}. To finish it: {thread_id} --finish")
    else:
        print("Not paid")


def main():
    parser = argparse.ArgumentParser(description="See the claims saved by experiment 5, and approve the ones that are waiting")
    parser.add_argument("thread", nargs="?", help="the name of a saved claim, for example CLM-1317-3fa9c2d1")
    parser.add_argument("--approve", metavar="NAME", help="approve that claim, with the name of the person who does it")
    parser.add_argument("--finish", action="store_true", help="pay that claim, if it was approved but the payment was cut short")
    options = parser.parse_args()
    if options.approve is not None and not (options.thread and options.approve.strip()):
        parser.error('to approve, give the claim and your name, for example: CLM-1317-3fa9c2d1 --approve "Dana"')

    if options.finish and (options.approve or not options.thread):
        parser.error("to finish a payment, give only the claim, for example: CLM-1317-3fa9c2d1 --finish")

    # tracing_context: this is not an experiment, so nothing is sent to LangSmith.
    with open_database() as pool, tracing_context(enabled=False):
        graph = build_graph(pool, no_model, no_model)
        if not options.thread:
            show_unpaid(graph, pool)
            show_waiting(graph, pool)
            return
        state = graph.get_state(thread_config(options.thread))
        if not state.values:
            raise SystemExit(f"Nothing is saved as {options.thread}. Without a name, this script lists the claims that are waiting")
        try:
            if options.approve:
                if payment_was_cut_short(state):
                    raise SystemExit(f"{options.thread} is not waiting for approval: {unpaid_reason(state)}. To go on with it, use --finish instead of --approve")
                if not state.interrupts:
                    raise SystemExit(f"{options.thread} is not waiting for approval. To see how it ended, write its name without --approve")
                approve(graph, options.thread, options.approve.strip())
                print(f"Approved by {options.approve.strip()}\n")
            if options.finish:
                if not payment_was_cut_short(state):
                    raise SystemExit(f"{options.thread} has no payment to finish. To see where it is, write its name without --finish")
                carry_on(graph, options.thread)  # it goes on from the last checkpoint, until it is paid or needs a person
                print("Finished. This is how it is now:\n")
        except psycopg.Error as error:
            raise SystemExit(
                f"The database failed: {' '.join(str(error).split())}\n"
                f"Nothing is paid twice, so it is safe to try again. To see where the claim was left, write its name alone: {options.thread}"
            ) from None
        show_steps(graph, pool, options.thread)


if __name__ == "__main__":
    main()
