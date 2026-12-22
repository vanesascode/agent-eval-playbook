"""Experiment 1: the baseline, with LangSmith.

The data, the agent, the scoring and the views live in common.py. What is left here is the LangSmith part:

  1. Upload the claims to LangSmith as a dataset (inputs = claim, outputs = handler's decision).
  2. `client.evaluate` runs the agent on every example (the "target"),
     then scores each example (evaluator) and the whole run (summary evaluator).

Run it with:  uv run python run_langsmith.py
"""

import datetime
import os

import pandas as pd
from langsmith import Client

from common import (
    DATASET, # nombre del dataset
    DATASET_DESCRIPTION,
    N_TIMES, # número de veces que se corre el experimento
    MODEL,
    REASONING_EFFORT,
    TINY, # si se corre solo con los claims tiny
    baseline_agent, # el agente baseline con create_agent(llm, tools, system_message)
    claims, # la lista de casos particulares a analizar
    decide,
    experiment_name, # el nombre del experimento en LangSmith: carpeta, modelo y nivel
    expected_output,
    is_right,
    is_tiny,
    mistake_cost,
    recorded,
    reject_other_arguments,
    run_scores,
    score_table,
    show_claims_to_run,
    show_report,
)

# LangChain sends a trace of every call to LangSmith when this is set.
os.environ.setdefault("LANGSMITH_TRACING", "true")
client = Client()  # reads LANGSMITH_API_KEY (and LANGSMITH_ENDPOINT, if not the US cloud) from the environment


def baseline_target(inputs): # TARGET
    """The target LangSmith runs on each example: the baseline agent on one claim. `inputs` is the example's inputs."""
    return decide(baseline_agent, inputs["claim"])


def score_claim(outputs, reference_outputs): # SCORE_CASE
    """Evaluator (one example): whether the agent got the claim right, and the cost of its mistake."""
    if not outputs or "decision" not in outputs:
        return {"results": []}  # the call failed: there is no answer to score (the failure is already in the experiment)
    return {"results": [
        # estos dos resultados se muestran en cada fila del EXPERIMENT dentro de LangSmith
        {"key": "right", "score": int(is_right(outputs, reference_outputs))},
        {"key": "mistake_cost", "score": mistake_cost(outputs, reference_outputs)},
    ]}


def score_run(runs, examples):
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
        client.create_dataset(DATASET, description=DATASET_DESCRIPTION)
    # Claims are recognised by claim_id. LangSmith picks the example ids: it never lets the id of a deleted example be used again.
    uploaded = {example.metadata["claim_id"] for example in client.list_examples(dataset_name=DATASET)}
    new_examples = [
        {
            "inputs": {"claim": claim},
            "outputs": expected_output(claim),
            "metadata": {"claim_id": claim["claim_id"], "tiny": is_tiny(claim)},
        }
        for claim in claims
        if claim["claim_id"] not in uploaded
    ]
    if new_examples:
        client.create_examples(dataset_name=DATASET, examples=new_examples)
        print(f"Uploaded the {len(new_examples)} claims of {DATASET} that were not in LangSmith yet (always the whole dataset, also with TINY)")


def run_baseline(): # RUN_EXPERIMENT
    """Experiment 1: run the baseline agent N_TIMES over the dataset. Returns one table with every run."""
    upload_dataset()
    all_examples = list(client.list_examples(dataset_name=DATASET))
    examples = [example for example in all_examples if example.metadata["tiny"]] if TINY else all_examples

    tables = []
    # One tag for the N_TIMES experiments of this launch, so compare_experiments_from_langsmith.py --models can group them.
    batch = datetime.datetime.now().isoformat()
    for run in range(1, N_TIMES + 1):
        recorded.clear()
        baseline = client.evaluate(
            baseline_target,
            data=examples,
            evaluators=[score_claim],
            summary_evaluators=[score_run],
            experiment_prefix=experiment_name(__file__),
            metadata={"model": MODEL, "reasoning": REASONING_EFFORT, "technique": "Agent + record_decision", "kind": "Agent", "batch": batch},
            description="The agent works out each payout itself",
            max_concurrency=1,  # one claim at a time: `recorded` is shared state
        )
        pairs = [(row["example"].metadata["claim_id"], row["run"].outputs, row["example"].outputs) for row in baseline if row["run"].outputs and "decision" in row["run"].outputs]
        if not pairs:
            raise SystemExit("Every claim failed, so there is nothing to score. The first error is printed above (look for \'Error running target function\').")
        tables.append(score_table(pairs).assign(run=run))
    return pd.concat(tables, ignore_index=True)


if __name__ == "__main__":
    reject_other_arguments()
    # lo primero que ocurre es que el agente baseline se carga y imprime el grafo

    show_claims_to_run()

    # decision
    # approve    14
    # refer       6
    # decline     5

    show_report(run_baseline())
