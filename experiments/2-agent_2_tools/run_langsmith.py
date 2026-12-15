import datetime
import os
import uuid

import pandas as pd
from langsmith import Client

from common import (
    DATASET,
    N_TIMES,
    MODEL,
    REASONING_EFFORT,
    TINY,
    claims,
    claims_overview,
    decide,
    experiment_name,
    expected_output,
    is_right,
    is_tiny,
    mistake_cost,
    payout_agent,
    recorded,
    run_scores,
    score_table,
    show_report,
)

os.environ.setdefault("LANGSMITH_TRACING", "true")
client = Client()


def payout_tool_target(inputs): # TARGET
    """The target LangSmith runs on each example: the payout tool agent on one claim."""
    return decide(payout_agent, inputs["claim"])


def score_claim(outputs, reference_outputs): # SCORE_CASE
    """Evaluator (one example): whether the agent got the claim right, and the cost of its mistake."""
    if not outputs or "decision" not in outputs:
        return {"results": []}  # the call failed: there is no answer to score (the failure is already in the experiment)
    return {"results": [
        {"key": "right", "score": int(is_right(outputs, reference_outputs))},
        {"key": "mistake_cost", "score": mistake_cost(outputs, reference_outputs)},
    ]}


def score_run(runs, examples): # SCORE_RUN 
    """Summary evaluator (whole run): LangSmith gives it every run and every example of the experiment."""
    expected_by_id = {example.id: example for example in examples}
    pairs = []
    for run in runs:
        if not run.outputs or "decision" not in run.outputs:
            continue  # the call failed (error in the experiment): no answer to score
        example = expected_by_id[run.reference_example_id]
        pairs.append((example.metadata["claim_id"], run.outputs, example.outputs))
    if not pairs:
        return {"results": []}  # every claim failed: nothing to score
    scores = run_scores(score_table(pairs))
    return {"results": [{"key": name, "score": float(value)} for name, value in scores.items()]}


def upload_dataset():
    """Upload the claims as a LangSmith dataset. Only the examples that are not in the dataset yet are created."""
    if not client.has_dataset(dataset_name=DATASET):
        client.create_dataset(DATASET, description="Harder claims with the handlers' decisions")
    existing_ids = {example.id for example in client.list_examples(dataset_name=DATASET)}
    new_examples = [
        {
            "id": uuid.uuid5(uuid.NAMESPACE_URL, claim["claim_id"]),
            "inputs": {"claim": claim},
            "outputs": expected_output(claim),
            "metadata": {"claim_id": claim["claim_id"], "tiny": is_tiny(claim)},
        }
        for claim in claims
        if uuid.uuid5(uuid.NAMESPACE_URL, claim["claim_id"]) not in existing_ids
    ]
    if new_examples:
        client.create_examples(dataset_name=DATASET, examples=new_examples)
    print(f"Dataset {DATASET}: {len(existing_ids)} examples already there, {len(new_examples)} uploaded")


def run_payout_tool():
    """Experiment 2: run the payout tool agent N_TIMES over the dataset. Returns one table with every run."""
    upload_dataset()
    all_examples = list(client.list_examples(dataset_name=DATASET))
    examples = [example for example in all_examples if example.metadata["tiny"]] if TINY else all_examples
    print(f"Running {len(examples)} of the {len(all_examples)} claims")

    tables = []
    # One tag for the N_TIMES experiments of this launch, so compare_experiments_from_langsmith.py --models can group them.
    batch = datetime.datetime.now().isoformat()
    for run in range(1, N_TIMES + 1):
        recorded.clear()
        payout_tool = client.evaluate(
            payout_tool_target,
            data=examples,
            evaluators=[score_claim],
            summary_evaluators=[score_run],
            experiment_prefix=experiment_name("Payout-tool"),
            metadata={"model": MODEL, "reasoning": REASONING_EFFORT, "technique": "Agent + payout tool", "kind": "Agent", "batch": batch},
            description="The agent works out each payout with the payout tool",
            max_concurrency=1,
        )
        pairs = [(row["example"].metadata["claim_id"], row["run"].outputs, row["example"].outputs) for row in payout_tool if row["run"].outputs and "decision" in row["run"].outputs]
        if not pairs:
            raise SystemExit("Every claim failed, so there is nothing to score. The first error is printed above (look for \'Error running target function\').")
        tables.append(score_table(pairs).assign(run=run))
    return pd.concat(tables, ignore_index=True)


if __name__ == "__main__":
    print(claims_overview()["decision"].value_counts())
    show_report(run_payout_tool(), experiment_name("Payout-tool"))
