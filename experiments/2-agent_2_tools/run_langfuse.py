import pandas as pd
from langfuse import Evaluation, get_client
from langfuse.langchain import CallbackHandler

from common import (
    DATASET,
    N_TIMES,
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

langfuse = get_client()
langfuse_handler = CallbackHandler()


def payout_tool_task(*, item, **kwargs):
    """The task Langfuse runs on each dataset item: the payout tool agent on one claim."""
    return decide(payout_agent, item.input, config={"callbacks": [langfuse_handler]})


def score_claim(*, output, expected_output, **kwargs):
    """Item evaluator: whether the agent got the claim right, and the cost of its mistake."""
    return [
        Evaluation(name="right", value=int(is_right(output, expected_output))),
        Evaluation(name="mistake_cost", value=mistake_cost(output, expected_output)),
    ]


def to_pairs(item_results):
    """Langfuse's results as the (claim_id, output, expected) triples that score_table takes."""
    return [(result.item.id, result.output, result.item.expected_output) for result in item_results]


def score_run(*, item_results, **kwargs):
    """Run evaluator: the scores for the whole run."""
    scores = run_scores(score_table(to_pairs(item_results)))
    return [Evaluation(name=name, value=float(value)) for name, value in scores.items()]


def upload_dataset():
    """Upload the claims as a Langfuse dataset. Item id = claim id, so re-running updates in place."""
    langfuse.create_dataset(name=DATASET, description="Harder claims with the handlers' decisions")
    for claim in claims:
        langfuse.create_dataset_item(
            dataset_name=DATASET,
            id=claim["claim_id"],
            input=claim,
            expected_output=expected_output(claim),
            metadata={"tiny": is_tiny(claim)},
        )


def run_payout_tool():
    """Experiment 2: run the payout tool agent N_TIMES over the dataset. Returns one table with every run."""
    upload_dataset()
    dataset = langfuse.get_dataset(DATASET)
    items = dataset.items
    if TINY:
        items = [item for item in items if item.metadata["tiny"]]
    print(f"Running {len(items)} of the {len(dataset.items)} claims")

    tables = []
    for run in range(1, N_TIMES + 1):
        recorded.clear()
        payout_tool = langfuse.run_experiment(
            name=experiment_name("Payout-tool"),
            description="The agent works out each payout with the payout tool",
            data=items,
            task=payout_tool_task,
            evaluators=[score_claim],
            run_evaluators=[score_run],
            max_concurrency=1,
        )
        print(payout_tool.format())
        tables.append(score_table(to_pairs(payout_tool.item_results)).assign(run=run))
    return pd.concat(tables, ignore_index=True)


if __name__ == "__main__":
    if not langfuse.auth_check():
        raise SystemExit("Langfuse auth failed: check LANGFUSE_* in .env")

    print(claims_overview()["decision"].value_counts())
    show_report(run_payout_tool(), experiment_name("Payout-tool"))
