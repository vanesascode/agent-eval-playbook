"""See what experiment 4 has saved in the database, and approve the claims that are waiting. It is free: no model is called.

From experiments/:

    uv run python 4-agent_langgraph_checkpoints/show_checkpoints.py                                      the claims that are waiting
    uv run python 4-agent_langgraph_checkpoints/show_checkpoints.py CLM-1317-3fa9c2d1                    every step saved of one claim
    uv run python 4-agent_langgraph_checkpoints/show_checkpoints.py CLM-1317-3fa9c2d1 --approve "Dana"   approve it: it is paid

Approving only adds a row to the payments table. It does not change the scores of the experiment.
"""

import argparse
import sys
from pathlib import Path

from langsmith import tracing_context

sys.path.insert(0, str(Path(__file__).parents[1]))  # so that `shared` is found
import shared.settings  # noqa: E402, F401  (it loads .env)
from database import find_payments, find_waiting_threads, open_database  # noqa: E402
from graph import approve, build_graph, thread_config  # noqa: E402

LIMIT = 50


def no_model(*args):
    raise RuntimeError("This script does not call the model")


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
    else:
        print("Not paid")


def main():
    parser = argparse.ArgumentParser(description="See the claims saved by experiment 4, and approve the ones that are waiting")
    parser.add_argument("thread", nargs="?", help="the name of a saved claim, for example CLM-1317-3fa9c2d1")
    parser.add_argument("--approve", metavar="NAME", help="approve that claim, with the name of the person who does it")
    options = parser.parse_args()
    if options.approve is not None and not (options.thread and options.approve.strip()):
        parser.error('to approve, give the claim and your name, for example: CLM-1317-3fa9c2d1 --approve "Dana"')

    # tracing_context: this is not an experiment, so nothing is sent to LangSmith.
    with open_database() as pool, tracing_context(enabled=False):
        graph = build_graph(pool, no_model, no_model)
        if not options.thread:
            show_waiting(graph, pool)
            return
        state = graph.get_state(thread_config(options.thread))
        if not state.values:
            raise SystemExit(f"Nothing is saved as {options.thread}. Without a name, this script lists the claims that are waiting")
        if options.approve:
            if not state.interrupts:
                raise SystemExit(f"{options.thread} is not waiting for approval. To see how it ended, write its name without --approve")
            approve(graph, options.thread, options.approve.strip())
            print(f"Approved by {options.approve.strip()}\n")
        show_steps(graph, pool, options.thread)


if __name__ == "__main__":
    main()
