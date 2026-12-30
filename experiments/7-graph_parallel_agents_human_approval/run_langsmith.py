"""Experiment 7: the agent of experiment 5, working several claims at once. The ones that need a person wait without stopping the others.

The graph of one claim is in claim_graph.py, the one that hands out the claims in dispatcher.py, and the database in database.py.
It needs DATABASE_URL in .env (a Supabase project). To see the claims that are waiting and decide on them, review_claims.py.

From experiments/:

    uv run python 7-graph_parallel_agents_human_approval/run_langsmith.py                      a new batch
    uv run python 7-graph_parallel_agents_human_approval/run_langsmith.py --resume 3fa9c2d1    finish a batch that was cut short
"""

import argparse
import sys
import uuid
from pathlib import Path

from langchain_core.messages import HumanMessage, SystemMessage

sys.path.insert(0, str(Path(__file__).parents[1]))  # so that `shared` is found
from database import BatchRunning, open_database, save_batch, save_langsmith_rows  # noqa: E402
from dispatcher import run_batch, show_summary, why_not_resume  # noqa: E402
from langsmith_notes import send_decisions  # noqa: E402
from shared.claims import DATASET_KEY  # noqa: E402
from shared.colors import style  # noqa: E402
from shared.langsmith_run import client, run_experiment  # noqa: E402
from shared.model import build_llm  # noqa: E402
from shared.prompts import make_system_prompt  # noqa: E402
from shared.reports import show_answer, show_timeline  # noqa: E402
from shared.settings import MODEL, N_TIMES, REASONING_EFFORT  # noqa: E402
from shared.structured_decision import ask_for_decision  # noqa: E402
from shared.tools import calculate_payout  # noqa: E402

SCRIPT = "7-graph_parallel_agents_human_approval"
MODEL_NAME = f"{MODEL} with reasoning {REASONING_EFFORT}"

# How many claims are worked at the same time, at most. Try 5 first, and then 25 (all of them).
MAX_CONCURRENCY = 5

# Exactly the agent of experiment 5. If you change one, change the other: if not, you cannot compare them.
DECISION_LINE = "\nUse the payout tool to work out the payout on an approved claim. When you have decided, give your decision, the payout it returns and your reasons.\n"
SYSTEM_MESSAGE = SystemMessage(make_system_prompt(DECISION_LINE))
model_with_tools = build_llm().bind_tools([calculate_payout])


def call_agent(messages):
    """The model's next message."""
    return model_with_tools.invoke([SYSTEM_MESSAGE, *messages])


def call_decision(messages, claim_id):
    """The model's decision, after its work with the tools."""
    answer = ask_for_decision([SYSTEM_MESSAGE, *messages, HumanMessage("Record your decision on this claim.")], claim_id)
    show_answer(claim_id, answer)
    return answer


def take_resume_argument():
    """Read `--resume` from the command line and take it out of sys.argv, as `--dataset` does in shared/claims.py."""
    parser = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    parser.add_argument("--resume", metavar="BATCH")
    options, others = parser.parse_known_args()
    sys.argv[1:] = others
    if options.resume and N_TIMES > 1:
        raise SystemExit("A batch is one repetition: to finish it, set N_TIMES = 1 in shared/settings.py")
    return options.resume


def work_batch(pool, claims, resumed_batch, timelines):
    """Work a new batch, or finish the one in `resumed_batch`. Print how it went and return the answers."""
    batch_id = resumed_batch or uuid.uuid4().hex[:8]
    resume = style(f"uv run python {SCRIPT}/run_langsmith.py --resume {batch_id} --dataset {DATASET_KEY}", "command")
    if not resumed_batch:
        save_batch(pool, batch_id, [claim["claim_id"] for claim in claims], MODEL_NAME)
        print(f"{style(f'Batch {batch_id}', 'title')}, {MODEL_NAME}. If it is cut short, finish it with:\n{resume}\n", flush=True)
    try:
        answers, summary = run_batch(pool, batch_id, claims, call_agent, call_decision, MAX_CONCURRENCY)
    except KeyboardInterrupt:
        raise SystemExit(f"\n{style('Stopped with Ctrl+C', 'warning')}. The work done is saved, but the batch has no scores yet. To finish it:\n{resume}") from None
    except BatchRunning as error:
        raise SystemExit(str(error)) from None
    except ValueError as error:
        raise SystemExit(f"{error}. To finish a batch, use the same --dataset and the same TINY it was launched with") from None
    show_summary(summary, MAX_CONCURRENCY)
    if summary["continued"]:
        print(f"{style('WARNING', 'warning')}: this batch was started before, so it has no scores of time and no timeline: they would only show a part of the work")
    else:
        timelines.append(answers)
    if summary["waiting_for_approval"]:
        print(f"\nTo decide on the claims that are waiting:\n{style(f'uv run python {SCRIPT}/review_claims.py {batch_id}', 'command')}")
    print()
    return answers


def langsmith_rows_of(rows):
    """Which row of the experiment is each claim, as save_langsmith_rows wants it. The claims that failed have no thread in their answer."""
    project_ids = {name: client.read_project(project_name=name).id for name in {row["run"].session_name for row in rows}}
    return [(row["run"].id, project_ids[row["run"].session_name], row["run"].outputs["thread_id"]) for row in rows if row["run"].outputs and "thread_id" in row["run"].outputs]


def link_with_langsmith(pool, rows):
    """Save which row is each claim, and note there the decisions a person took before the batch was scored, for example if it was cut short."""
    langsmith_rows = langsmith_rows_of(rows)
    save_langsmith_rows(pool, langsmith_rows)
    send_decisions(pool, client, [thread_id for _, _, thread_id in langsmith_rows])


def main():
    resumed_batch = take_resume_argument()
    timelines = []  # the answers of each batch (one for each repetition), to draw them at the end
    with open_database() as pool:
        problem = why_not_resume(pool, resumed_batch, MODEL_NAME) if resumed_batch else ""
        if problem:
            raise SystemExit(f"{problem}\nTo see the latest batches:  uv run python {SCRIPT}/review_claims.py")
        try:
            run_experiment(
                script=__file__,
                technique="Agent (LangGraph) + payout tool + checkpoints, in parallel",
                kind="Agent",
                description=f"The agent as a LangGraph graph, working up to {MAX_CONCURRENCY} claims at once. The ones over $1,000 wait for a person",
                work_batch=lambda claims: work_batch(pool, claims, resumed_batch, timelines),
                after_scoring=lambda rows: link_with_langsmith(pool, rows),
                metadata={"max_concurrency": MAX_CONCURRENCY},
            )
        finally:
            # The charts go last: if one could not be drawn, the scores of a batch that is already paid for are safe in LangSmith.
            for answers in timelines:
                show_timeline(answers, f"Claims worked at the same time (MAX_CONCURRENCY = {MAX_CONCURRENCY})")


if __name__ == "__main__":
    main()
