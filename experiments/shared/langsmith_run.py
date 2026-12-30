"""Running an experiment in LangSmith. It is the same for all of them: each one only brings its `decide`.

  1. Upload the claims to LangSmith as a dataset (inputs = claim, outputs = handler's decision).
  2. `client.evaluate` runs `decide` on every example (the "target"),
     then scores each example (evaluator) and the whole run (summary evaluator).
  3. Show the report.
"""

import asyncio
import datetime
import inspect
import os

import pandas as pd
from langsmith import Client

from shared.claims import (
    DATASET, # name of the dataset
    DATASET_DESCRIPTION,
    claims, # the list of cases to analyse
    expected_output,
    is_tiny,
    reject_other_arguments,
    show_claims_to_run,
)
from shared.colors import style
from shared.reports import show_report
from shared.scoring import found_fact, is_right, mistake_cost, needs_approval, run_scores, score_table, unsupervised_mistake
from shared.settings import (
    MODEL,
    N_TIMES, # how many times the experiment is run
    REASONING_EFFORT,
    TINY, # whether only the tiny claims are run
    experiment_name, # the name of the experiment in LangSmith: folder, model and effort
)
from shared.tools import recorded

# LangChain sends a trace of every call to LangSmith when this is set.
os.environ.setdefault("LANGSMITH_TRACING", "true")
client = Client()  # reads LANGSMITH_API_KEY (and LANGSMITH_ENDPOINT, if not the US cloud) from the environment


def score_claim(outputs, reference_outputs): # SCORE_CASE
    """Evaluator (one example): whether the agent got the claim right, the cost of its mistake, whether a person has to approve it, and whether it found the fact it needed."""
    if not outputs or "decision" not in outputs:
        return {"results": []}  # the call failed: there is no answer to score (the failure is already in the experiment)
    results = [
        # these results are shown in each row of the EXPERIMENT in LangSmith
        {"key": "right", "score": int(is_right(outputs, reference_outputs))},
        {"key": "mistake_cost", "score": mistake_cost(outputs, reference_outputs)},
        {"key": "needs_approval", "score": int(needs_approval(outputs))},
        {"key": "unsupervised_mistake", "score": unsupervised_mistake(outputs, reference_outputs)},
    ]
    found = found_fact(outputs, reference_outputs)
    if found is not None:
        results.append({"key": "found_fact", "score": int(found)})
    return {"results": results}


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


def look_up(answers):
    """A `decide` that does not work the claim: it returns the answer that the batch already has for it."""
    def decide(claim):
        answer = answers[claim["claim_id"]]
        if "error" in answer:
            raise RuntimeError(answer["error"])  # LangSmith saves it as a failed claim, as in the other experiments
        return answer

    return decide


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


def evaluate(decide, options):
    """Run `decide` on the examples in LangSmith and return one row for each. The target is what LangSmith runs on each example."""
    def target(inputs): # TARGET
        return decide(inputs["claim"])

    return list(client.evaluate(target, **options))


async def evaluate_async(decide, options):
    """The same as `evaluate`, for a `decide` that is asynchronous (experiment 4, because the memory tools are)."""
    async def target(inputs): # TARGET
        return await decide(inputs["claim"])

    return [row async for row in await client.aevaluate(target, **options)]


def run_experiment(decide=None, *, script, technique, kind, description, prepare=None, work_batch=None, after_scoring=None, metadata=None): # RUN_EXPERIMENT
    """Run an experiment N_TIMES over the dataset, and show its report.

    decide: takes a claim and returns the answer (decision, payout, rationale, cost, seconds). It can be `async`.
    script: `__file__`. The folder it is in gives the experiment its name.
    technique, kind, description: how the experiment is described in LangSmith. kind is "LLM" (one call) or "Agent".
    prepare: an `async` function to run once before the first claim, if the experiment needs it.
    work_batch: instead of `decide`, for an experiment that works all the claims at once (experiments 6 and 7). It takes the list of claims
        and returns {claim_id: answer}. The answer of a claim that failed is {"error": the reason}.
    after_scoring: a function to call after each repetition, with its rows of LangSmith. It goes before the report, so that it is done even if the report fails.
    metadata: more details to save with the experiment in LangSmith.
    """
    reject_other_arguments()
    show_claims_to_run()
    name = experiment_name(script)
    # One tag for the N_TIMES experiments of this launch, so compare_experiments_from_langsmith.py --models can group them.
    batch = datetime.datetime.now().isoformat()

    tables, failed = [], 0
    with asyncio.Runner() as runner:  # one event loop for all the repetitions: the model's connection stays tied to the first one it uses
        if prepare:
            runner.run(prepare())
        upload_dataset()
        all_examples = list(client.list_examples(dataset_name=DATASET))
        examples = [example for example in all_examples if example.metadata["tiny"]] if TINY else all_examples

        for run in range(1, N_TIMES + 1):
            recorded.clear()
            if work_batch:
                # First the whole batch is worked. Then LangSmith goes through the claims one by one, but each answer is already there: it only
                # scores it, and calls no model. That is why the latency it shows for each row is almost 0: the real times are in our scores.
                decide = look_up(work_batch([example.inputs["claim"] for example in examples]))
            options = {
                "data": examples,
                "evaluators": [score_claim],
                "summary_evaluators": [score_run],
                "experiment_prefix": name,
                "metadata": {"model": MODEL, "reasoning": REASONING_EFFORT, "technique": technique, "kind": kind, "tiny": TINY, "batch": batch, **(metadata or {})},
                "description": description,
                "max_concurrency": 1,  # one claim at a time: `recorded` is shared state
            }
            rows = runner.run(evaluate_async(decide, options)) if inspect.iscoroutinefunction(decide) else evaluate(decide, options)
            pairs = [(row["example"].metadata["claim_id"], row["run"].outputs, row["example"].outputs) for row in rows if row["run"].outputs and "decision" in row["run"].outputs]
            failed += len(rows) - len(pairs)
            if not pairs:
                raise SystemExit("Every claim failed, so there is nothing to score. The first error is printed above (look for 'Error running target function').")
            if after_scoring:
                after_scoring(rows)
            tables.append(score_table(pairs).assign(run=run))
    show_report(pd.concat(tables, ignore_index=True), name)
    if failed:
        print(f"\n{style('WARNING', 'warning')}: {failed} of the {len(examples) * N_TIMES} answers failed and are NOT in these scores. The errors are printed above")
