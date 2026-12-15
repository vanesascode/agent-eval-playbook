"""Experiment 1: the baseline, with LangSmith.

Same experiment as baseline_experiment_langfuse.py, with LangSmith in place of Langfuse. Everything that
does not depend on the platform (data, agent, scoring, views) lives in baseline_common.py. What is left here:

  1. Upload the claims to LangSmith as a dataset (inputs = claim, outputs = handler's decision).
  2. `client.evaluate` runs the agent on every example (the "target"),
     then scores each example (evaluator) and the whole run (summary evaluator).

Langfuse -> LangSmith, side by side:
  langfuse.run_experiment(task, evaluators, run_evaluators)  ->  client.evaluate(target, evaluators, summary_evaluators)
  Evaluation(name, value)                                    ->  {"key": name, "score": value}
  CallbackHandler passed in the config                       ->  LANGSMITH_TRACING=true (LangChain traces itself)
  create_dataset_item(id, input, expected_output)            ->  create_examples(inputs, outputs, id)

Run it with:  uv run python baseline_experiment_langsmith.py
"""

import os
import uuid

import pandas as pd
from langsmith import Client

from baseline_common import (
    DATASET, # nombre del dataset
    N_TIMES, # número de veces que se corre el experimento
    TINY, # si se corre solo con los claims tiny
    baseline_agent, # el agente baseline con create_agent(llm, tools, system_message)
    claims, # la lista de casos particulares a analizar
    claims_overview,
    decide, # la función que ejecuta el agente baseline sobre un claim
    expected_output,
    is_right,
    is_tiny,
    mistake_cost,
    recorded,
    run_scores,
    score_table,
    show_report,
)

# LangChain sends a trace of every call to LangSmith when this is set (no callback handler needed).
os.environ.setdefault("LANGSMITH_TRACING", "true")
client = Client()  # reads LANGSMITH_API_KEY (and LANGSMITH_ENDPOINT, if not the US cloud) from the environment


def baseline_target(inputs): # TARGET
    """The target LangSmith runs on each example: the baseline agent on one claim. `inputs` is the example's inputs."""
    return decide(baseline_agent, inputs["claim"])


def score_claim(outputs, reference_outputs): # SCORE_CASE
    """Evaluator (one example): whether the agent got the claim right, and the cost of its mistake."""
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
        example = expected_by_id[run.reference_example_id]
        pairs.append((example.metadata["claim_id"], run.outputs, example.outputs))
    scores = run_scores(score_table(pairs))
    return {"results": [{"key": name, "score": float(value)} for name, value in scores.items()]}


def upload_dataset():
    """Upload the claims as a LangSmith dataset. Only the examples that are not in the dataset yet are created."""
    if not client.has_dataset(dataset_name=DATASET):
        client.create_dataset(DATASET, description="Harder claims with the handlers' decisions")
    # create_examples fails with a 409 Conflict if an example id already exists, so we only send the missing ones.
    existing_ids = {example.id for example in client.list_examples(dataset_name=DATASET)}
    new_examples = [
        {
            "id": uuid.uuid5(uuid.NAMESPACE_URL, claim["claim_id"]),  # LangSmith ids must be UUIDs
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


def run_baseline(): # RUN_EXPERIMENT
    """Experiment 1: run the baseline agent N_TIMES over the dataset. Returns one table with every run."""
    upload_dataset()
    all_examples = list(client.list_examples(dataset_name=DATASET))
    examples = [example for example in all_examples if example.metadata["tiny"]] if TINY else all_examples
    print(f"Running {len(examples)} of the {len(all_examples)} claims")

    tables = []
    for run in range(1, N_TIMES + 1):
        recorded.clear()
        baseline = client.evaluate(
            baseline_target,
            data=examples,
            evaluators=[score_claim],
            summary_evaluators=[score_run],
            experiment_prefix="Baseline",
            description="The agent works out each payout itself",
            max_concurrency=1,  # one claim at a time: `recorded` is shared state
        )
        pairs = [(row["example"].metadata["claim_id"], row["run"].outputs, row["example"].outputs) for row in baseline]
        tables.append(score_table(pairs).assign(run=run))
    return pd.concat(tables, ignore_index=True)


if __name__ == "__main__":
    # lo primero que ocurre es que el agente baseline se carga y imprime el grafo

    print(claims_overview()["decision"].value_counts()) # solo imprimimo una column de la tabla para ver cuántos casos hay de cada tipo de decisión:

    # decision
    # approve    14
    # refer       6
    # decline     5

    show_report(run_baseline())
