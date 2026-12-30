"""See the claims of experiment 7 that are waiting for a person, and approve or reject them. It is free: no model is called.

From experiments/, with the names that the program itself shows:

    uv run python 7-graph_parallel_agents_human_approval/review_claims.py                                   the latest batches
    uv run python 7-graph_parallel_agents_human_approval/review_claims.py 3fa9c2d1                          the claims of a batch that are waiting
    uv run python 7-graph_parallel_agents_human_approval/review_claims.py CLM-1317-3fa9c2d1 --approve "Dana"
    uv run python 7-graph_parallel_agents_human_approval/review_claims.py CLM-1317-3fa9c2d1 --reject "Dana" --reason "The receipt is missing"
    uv run python 7-graph_parallel_agents_human_approval/review_claims.py CLM-1317-3fa9c2d1 --finish        if its payment was cut short
    uv run python 7-graph_parallel_agents_human_approval/review_claims.py 3fa9c2d1 --send                   if LangSmith failed: send it the decisions it does not have

You can approve or reject several at once: write their names one after another.

The decision is saved in the database, and added to the claim in LangSmith as the score `person_approved`. A payment is only a row in a table.
"""

import argparse
import json
import sys
from pathlib import Path

import psycopg
from langsmith import Client, tracing_context

sys.path.insert(0, str(Path(__file__).parents[1]))  # so that `shared` is found
import shared.settings  # noqa: E402, F401  (it loads .env)
from claim_graph import CannotReview, build_claim_graph, is_cut_short, is_waiting, review, thread_config, work_until_done_or_waiting  # noqa: E402
from database import count_scored, find_batch, find_decisions_to_note, find_latest_batches, find_payments, is_batch_running, open_database  # noqa: E402
from langsmith_notes import send_decisions  # noqa: E402
from shared.claims import DATA, DATASETS  # noqa: E402
from shared.colors import count_problem, style  # noqa: E402

SCRIPT = "7-graph_parallel_agents_human_approval"
LATEST = 10


def command(arguments):
    """The whole command, ready to copy and paste."""
    return style(f"uv run python {SCRIPT}/review_claims.py {arguments}", "command")


def resume_command(batch_id, claim_ids):
    """The whole command to finish a batch. The dataset is the one that has these claims: no claim is in two of them."""
    for key, dataset in DATASETS.items():
        if set(claim_ids) <= {claim["claim_id"] for claim in json.loads((DATA / "evals" / dataset["folder"] / "claims.json").read_text(encoding="utf-8"))}:
            return style(f"uv run python {SCRIPT}/run_langsmith.py --resume {batch_id} --dataset {key}", "command")
    return style(f"uv run python {SCRIPT}/run_langsmith.py --resume {batch_id}", "command")


def no_model(*args):
    raise RuntimeError("This script does not call the model")


def show_batches(pool):
    """Print the latest batches."""
    batches = find_latest_batches(pool, LATEST)
    if not batches:
        print(f"There are no batches yet. To launch one:\n{style(f'uv run python {SCRIPT}/run_langsmith.py', 'command')}")
        return
    header = f"{'BATCH':<10} {'LAUNCHED (UTC)':<17} {'CLAIMS':>6} {'SCORED':>6} {'DECIDED BY A PERSON':>20} {'PAID':>5}"
    print(f"{style('The latest batches', 'title')}\n\n{style(header, 'grey')}")
    for batch in batches:
        print(f"{batch['batch_id']:<10} {batch['created_at']:%Y-%m-%d %H:%M}  {batch['claims']:>6} {style(f"{batch['scored']:>6}", 'good' if batch['scored'] == batch['claims'] else 'warning')} {batch['reviewed']:>20} {batch['paid']:>5}")
    if any(batch["scored"] < batch["claims"] for batch in batches):
        print(f"\n{style('SCORED is less than CLAIMS', 'warning')}: those batches are not finished, or some claim failed. Add the name of the batch to see what is missing")
    print(f"\nTo see the claims of one that are waiting, add its name. For the latest:\n{command(batches[0]['batch_id'])}")


def show_batch(pool, graph, batch_id, threads):
    """Print the claims of a batch that are waiting for a person, and the ones that were left half done."""
    snapshots = {thread_id: graph.get_state(thread_config(thread_id)) for thread_id in threads.values()}
    waiting = {thread_id: snapshot for thread_id, snapshot in snapshots.items() if is_waiting(snapshot)}
    unpaid = [thread_id for thread_id, snapshot in snapshots.items() if is_cut_short(snapshot) and "decision" in snapshot.values]
    undecided = [thread_id for thread_id, snapshot in snapshots.items() if "decision" not in snapshot.values]

    print(f"{style(f'Batch {batch_id}', 'title')}: {len(threads)} claims, {len(find_payments(pool, batch_id))} paid, {count_problem(len(waiting), 'waiting for a person', 'warning')}\n")
    for thread_id, snapshot in waiting.items():
        print(f"{style(thread_id, 'title')}   {style(f"${snapshot.values['payout']:,.2f}", 'warning')}\n    {snapshot.values['rationale']}")
    if waiting:
        example = next(iter(waiting))
        approve, reject = f'{example} --approve "Dana"', f'{example} --reject "Dana" --reason "The receipt is missing"'
        print(f"\nTo decide, with your name instead of Dana's (you can write several claims, one after another):\n{command(approve)}\n{command(reject)}")
    to_note = len(find_decisions_to_note(pool, threads.values()))
    if to_note:
        print(f"{style(f'\nDecisions that are not in LangSmith yet: {to_note}', 'warning')}. To send them:\n{command(f'{batch_id} --send')}")
    not_scored = len(threads) - count_scored(pool, batch_id)
    if (unpaid or undecided or not_scored) and is_batch_running(pool, batch_id):
        print(f"\nThe batch is still being worked: {len(undecided)} claims have no decision yet")
        return
    if unpaid:
        print(style(f"\nHalf done ({len(unpaid)}): the decision is made, but the program was cut short before the end: {' '.join(unpaid)}", "warning"))
        print(f"To finish them:\n{command(' '.join(unpaid) + ' --finish')}")
    if undecided or not_scored:
        price = "It calls the model, so it costs money" if undecided else "It is free: the model has already answered them all"
        print(style(f"\nThe batch is not finished: {len(undecided)} claims have no decision of the agent, and {not_scored} have no scores in LangSmith", "warning"))
        print(f"To finish it. {price}:\n{resume_command(batch_id, threads)}")


def decide(pool, graph, thread_id, options):
    """Give one claim the person's decision and print what has happened."""
    approved, name = options.approve is not None, options.approve if options.approve is not None else options.reject
    decision = review(pool, graph, thread_id, approved, name, options.reason)
    result = "approved and paid" if decision["approved"] else "rejected, not paid"
    if (decision["approved"], decision["reviewed_by"]) != (approved, name.strip()):
        print(style(f"{thread_id}: {decision['reviewed_by']} had already decided: {result}. Your decision does not count", "warning"))
        return
    print(f"{thread_id}: {style(result, 'good' if decision['approved'] else 'bad')}")


def finish(graph, thread_id):
    """Finish a claim that was cut short after its decision. It calls no model."""
    snapshot = graph.get_state(thread_config(thread_id))
    if not is_cut_short(snapshot) or "decision" not in snapshot.values:
        raise CannotReview("It has nothing to finish here")
    after = work_until_done_or_waiting(graph, None, thread_id)
    print(f"{thread_id}: {'now it is waiting for a person' if is_waiting(after) else 'finished'}")


def read_options():
    parser = argparse.ArgumentParser(description="See the claims of experiment 7 that are waiting for a person, and decide on them")
    parser.add_argument("names", nargs="*", metavar="NAME", help="a batch, or one or more claims, as this program shows them")
    parser.add_argument("--approve", metavar="PERSON", help="approve the claims, with the name of the person who decides")
    parser.add_argument("--reject", metavar="PERSON", help="reject the claims, with the name of the person who decides")
    parser.add_argument("--reason", default="", help="why. It is needed to reject")
    parser.add_argument("--finish", action="store_true", help="finish claims that were cut short after their decision")
    parser.add_argument("--send", action="store_true", help="send to LangSmith the decisions of a batch that it does not have yet")
    options = parser.parse_args()
    actions = [options.approve is not None, options.reject is not None, options.finish, options.send]
    if sum(actions) > 1:
        parser.error("choose only one: --approve, --reject, --finish or --send")
    if any(actions) and not options.names:
        parser.error("write the name of the batch too, for example 3fa9c2d1" if options.send else "write the names of the claims too, for example CLM-1317-3fa9c2d1")
    if (options.send or not any(actions)) and len(options.names) > 1:
        parser.error("write the name of only one batch")
    options.on_a_batch = options.send or not any(actions)
    return options


def main():
    options = read_options()
    refused = 0
    # tracing_context: this is not an experiment, so its steps are not sent to LangSmith.
    with open_database() as pool, tracing_context(enabled=False):
        graph = build_claim_graph(pool, no_model, no_model)
        if not options.names:
            show_batches(pool)
            return
        if options.on_a_batch:
            threads = find_batch(pool, options.names[0])
            if not threads:
                raise SystemExit(f"There is no batch {options.names[0]}. Without a name, this program lists the latest ones")
            if options.send:
                if not find_decisions_to_note(pool, threads.values()):
                    print("There is nothing to send: LangSmith has all the decisions of this batch, or the batch has not been scored there yet")
                raise SystemExit(1 if send_decisions(pool, Client(), threads.values()) else 0)
            show_batch(pool, graph, options.names[0], threads)
            return
        for thread_id in options.names:
            try:
                finish(graph, thread_id) if options.finish else decide(pool, graph, thread_id, options)
            except CannotReview as error:
                refused += 1
                print(style(f"{thread_id}: not done. {error}", "bad"))
            except psycopg.Error as error:
                raise SystemExit(
                    f"{thread_id}: the database failed: {' '.join(str(error).split())}\n"
                    "Nothing is paid twice, so it is safe to try again. To see how the claim was left, write the name of its batch"
                ) from None
        send_decisions(pool, Client(), options.names)
    raise SystemExit(1 if refused else 0)


if __name__ == "__main__":
    main()
