# Lists all the experiment runs saved in LangSmith, of every dataset, the most recent first.
# It only reads: it calls no model and changes nothing.
#
# Usage (from experiments/):  uv run python list_runs_from_langsmith.py
# The names are the ones that compare_experiments_from_langsmith.py and export_rationales_from_langsmith.py take.

from langsmith import Client

from shared.claims import DATASETS

client = Client()  # reads LANGSMITH_API_KEY from the environment


def show_runs(dataset_key):
    """Print the runs of one dataset, one per line: when it was launched, how many claims it ran and its full name."""
    dataset = DATASETS[dataset_key]["name"]
    # In LangSmith an experiment is stored as a "project". With N_TIMES above 1, each repetition is one.
    runs = list(client.list_projects(reference_dataset_name=dataset)) if client.has_dataset(dataset_name=dataset) else []
    print(f"\nRuns with the dataset {dataset_key} ({len(runs)})")
    if runs:
        print(f"  {'LAUNCHED':<16}  {'CLAIMS':<9}  NAME")
    for run in sorted(runs, key=lambda run: run.start_time, reverse=True):
        tiny = (run.extra or {}).get("metadata", {}).get("tiny")
        claims = {True: "5 claims", False: "25 claims"}.get(tiny, "-")
        print(f"  {run.start_time.astimezone():%Y-%m-%d %H:%M}  {claims:<9}  {run.name}")


if __name__ == "__main__":
    for key in DATASETS:
        show_runs(key)
    print("\nTo compare two of them:            uv run python compare_experiments_from_langsmith.py NAME NAME")
    print("To see why one decided each thing: uv run python export_rationales_from_langsmith.py NAME")
    print("NAME can be only the folder, such as 3-agent_calculator: then the most recent run is used.")
    print("Both use the default dataset. For the runs of another one, add --dataset, for example: --dataset even-harder")
