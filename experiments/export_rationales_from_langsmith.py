# Exports a CSV with, for each claim, the handler's answer (the expected output in the dataset)
# beside the answer and the rationale of the agent in one or more LangSmith experiments.
#
# Where each thing is in LangSmith:
#   dataset    -> examples    (inputs = the claim, outputs = the handler's decision / payout / reason)
#   experiment -> root runs   (one per example; outputs = what the target returned: decision, payout, rationale...)
# Each run points to its example with run.reference_example_id, and that is how we pair them.
#
# It is in the experiments/ folder (outside each experiment) because it works for any experiment, present or future, in any folder.
# The experiments have to be from the same dataset. --dataset chooses which one (harder or even-harder);
# without it, DEFAULT_DATASET in shared/settings.py.
#
# Usage (from experiments/):  uv run python export_rationales_from_langsmith.py 3-agent_calculator
#                             uv run python export_rationales_from_langsmith.py 2-agent_basic 3-agent_calculator   (both, side by side)
# Each argument can be the folder of the experiment, alone or with the model and the effort (it takes the most recent run),
# or the full name (3-agent_calculator-openai-gpt-6-luna-none-b0b83a5a, exactly that run). With no arguments, it lists the experiments there are.
# The CSV is saved in this folder (experiments/), with the names asked for in its own: rationales_harder_2-agent_basic_vs_3-agent_calculator.csv

import asyncio
import datetime
import re
import sys
import uuid
from pathlib import Path

import pandas as pd
from langsmith import Client

from shared.claims import DATASET, DATASET_KEY
from shared.scoring import found_fact, is_right, mistake_cost

client = Client()  # reads LANGSMITH_API_KEY from the environment

# The server rejects queries that cover more than 401 days, so we only look this far back.
SEARCH_DAYS = 90


def names_from_command_line():
    """The experiment names given to the script. The terminal completes a folder as `.\\3-agent_calculator\\`: only the name is kept."""
    return [name.strip("./\\") for name in sys.argv[1:]]


def folder_of(project_name, model, reasoning):
    """The folder of the experiment that a LangSmith name belongs to: `3-agent_calculator-openai-gpt-6-luna-none-b0b83a5a` -> `3-agent_calculator`."""
    return project_name.split(f"-{model.replace('/', '-')}-{reasoning}-")[0]


def is_asked_for(project, name):
    """Whether a name written by the user (the folder, alone or with the model and the effort, or the full name) means this experiment."""
    if project.name == name:
        return True
    # The whole folder has to be the same: when 3-agent_calculator is asked for, a result of 3-agent_calculator_v2 will not do.
    meta = (project.extra or {}).get("metadata", {})
    folder = folder_of(project.name, meta.get("model", ""), meta.get("reasoning", ""))
    return project.name.startswith(f"{name}-") and (name == folder or name.startswith(f"{folder}-"))


def find_experiment(name_or_prefix):
    """The experiment with exactly that name, or else the most recent one of that folder (and model and effort, if they are given)."""
    # SDK call 1 - client.list_projects: in LangSmith an experiment is stored as a "project".
    # reference_dataset_name leaves only the experiments run on our dataset, and from those we take the ones that
    # match what we were asked for. The names look like "3-agent_calculator-openai-gpt-6-luna-none-b0b83a5a":
    # the prefix we gave in client.evaluate(experiment_prefix=...) plus a random suffix.
    experiments = [
        project
        for project in client.list_projects(reference_dataset_name=DATASET)
        if is_asked_for(project, name_or_prefix)
    ]
    if not experiments:
        raise SystemExit(f"No experiment starting with '{name_or_prefix}' found in dataset {DATASET}")
    # If we were given the full name, exactly that run; if it is a prefix, the most recent one.
    for project in experiments:
        if project.name == name_or_prefix:
            return project
    return max(experiments, key=lambda project: project.start_time)


def find_repetitions(name_or_prefix):
    """All the repetitions (N_TIMES) of the launch that `find_experiment` chooses. With a full name, only that one."""
    chosen = find_experiment(name_or_prefix)
    if chosen.name == name_or_prefix:
        return [chosen]
    batch = chosen.extra["metadata"]["batch"]  # the repetitions of one launch share this value
    return [
        project
        for project in client.list_projects(reference_dataset_name=DATASET)
        if is_asked_for(project, name_or_prefix) and project.extra["metadata"].get("batch") == batch
    ]


async def fetch_runs(project_ids):
    """The root runs of each experiment, keyed by project id."""
    since = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=SEARCH_DAYS)
    runs_by_project = {}
    for project_id in project_ids:
        # SDK call 2 - client.runs.query: the current, public way to query runs (client.list_runs is deprecated).
        # It is asynchronous: it returns a paginator that is read with "async for".
        # is_root=True: only the top run of each example (the target), not the calls inside it to the LLM or the tools.
        # selects: the only fields we ask the server for; "NAME" and "RUN_TYPE" are required by the Run schema.
        # min_start_time: required by the server, at most 401 days back.
        runs_by_project[project_id] = [
            run
            async for run in client.runs.query(
                project_ids=[project_id],
                is_root=True,
                selects=["ID", "NAME", "RUN_TYPE", "REFERENCE_EXAMPLE_ID", "OUTPUTS", "ERROR", "START_TIME", "END_TIME"],
                min_start_time=since,
            )
        ]
    return runs_by_project


def experiment_answers(runs, examples_by_id):
    """The agent's answer to each claim in one experiment, keyed by claim id."""
    answers = {}
    for run in runs:
        # reference_example_id comes as text; the examples are indexed by UUID.
        example = examples_by_id.get(uuid.UUID(str(run.reference_example_id)))
        if example is None:
            continue
        outputs = run.outputs or {}
        # A run that crashed (for example, because of OpenRouter's 429 limit) has run.error and no
        # decision in its outputs, so we save the reason instead of the answer.
        if run.error or "decision" not in outputs:
            answers[example.metadata["claim_id"]] = {"error": str(run.error or "no decision recorded")}
        else:
            answers[example.metadata["claim_id"]] = outputs
    return answers


def build_table(prefixes):
    """One row per claim: the handler's answer, then the answer of each experiment beside it."""
    # SDK call 3 - client.list_examples: all the examples in the dataset. Each one has the handler's
    # answer in example.outputs and our claim_id in example.metadata (put there by upload_dataset).
    examples = list(client.list_examples(dataset_name=DATASET))
    examples_by_id = {example.id: example for example in examples}

    rows = {
        example.metadata["claim_id"]: {
            "claim_id": example.metadata["claim_id"],
            "handler_decision": example.outputs["decision"],
            "handler_payout": example.outputs["payout"],
            "handler_reason": example.outputs["reason"],
        }
        for example in examples
    }
    expected_by_claim = {example.metadata["claim_id"]: example.outputs for example in examples}

    experiments = {}
    for prefix in prefixes:
        experiments[prefix] = find_experiment(prefix)
        print(f"{prefix}: using experiment {experiments[prefix].name}")

    # A single asyncio.run for all the queries: the asynchronous client stays tied to the first loop that uses it.
    runs_by_project = asyncio.run(fetch_runs([str(experiment.id) for experiment in experiments.values()]))

    run_claims = set()
    for prefix, experiment in experiments.items():
        # Prefix of the columns in the CSV; with the full name it includes the suffix, so two runs do not overwrite each other.
        label = prefix.lower().replace(" ", "_").replace("-", "_")
        for claim_id, answer in experiment_answers(runs_by_project[str(experiment.id)], examples_by_id).items():
            expected = expected_by_claim[claim_id]
            run_claims.add(claim_id)
            if "error" in answer:
                rows[claim_id][f"{label}_error"] = answer["error"][:200]
                continue
            rows[claim_id].update({
                f"{label}_decision": answer["decision"],
                f"{label}_payout": answer["payout"],
                # The same scoring functions as the experiment, so that the CSV matches the numbers in LangSmith.
                f"{label}_right": is_right(answer, expected),
                f"{label}_mistake_cost": mistake_cost(answer, expected),
                f"{label}_rationale": answer["rationale"],
            })
            found = found_fact(answer, expected)
            if found is not None:  # only the agents with memory, on the claims that need a fact
                rows[claim_id][f"{label}_found_fact"] = found
    # Only the claims that some experiment ran (with TINY = True, 5 of the 25).
    return pd.DataFrame([row for claim_id, row in rows.items() if claim_id in run_claims]).sort_values("claim_id")


if __name__ == "__main__":
    names = names_from_command_line()
    if not names:
        available = sorted({project.name for project in client.list_projects(reference_dataset_name=DATASET)})
        raise SystemExit('Pass at least one experiment name, for example: 3-agent_calculator\nExperiments in the dataset ' + DATASET + ':\n  ' + "\n  ".join(available))
    table = build_table(names)
    output = Path(__file__).parent / (re.sub(r"[^\w.-]", "_", f"rationales_{DATASET_KEY}_" + "_vs_".join(names)) + ".csv")
    # utf-8-sig adds a mark (BOM) so that Excel opens accents and symbols correctly.
    table.to_csv(output, index=False, encoding="utf-8-sig")
    print(f"{len(table)} claims written to {output}")
