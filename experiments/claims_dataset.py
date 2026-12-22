"""The claims every experiment runs on, and the choice of which set of claims: `--dataset`.

    uv run python run_langsmith.py                             the DEFAULT_DATASET of model_effort_times_variables.py
    uv run python run_langsmith.py --dataset even-harder       another one

The same option works in every script: the four experiments, run_experiment_with_various_models.py,
compare_experiments_from_langsmith.py and export_rationales_from_langsmith.py.

It is all here, and not in each common.py, because the experiments share the dataset in LangSmith: whichever runs
first uploads it, so all of them have to upload exactly the same thing.

To add a dataset: a folder in data/evals/ with claims.json, decisions.json and policies.json, and an entry in DATASETS.
"""

import argparse
import json
import sys
from pathlib import Path

from model_effort_times_variables import DEFAULT_DATASET, TINY

DATA = Path(__file__).parents[1] / "data"

# What you write after --dataset -> its folder in data/evals/, and its name and description in LangSmith.
DATASETS = {
    "harder": {
        "folder": "harder",
        "name": "harder-claims",
        "description": "Harder claims with the handlers' decisions",
    },
    # Most of these claims turn on a fact that is not in the claim (what a device is, when a storm was named...).
    # Those facts are in data/knowledge.json, and only experiment 3 can look them up.
    "even-harder": {
        "folder": "even_harder",
        "name": "even-harder-claims",
        "description": "Even harder claims with the handlers' decisions and the facts each one needs",
    },
}


def take_dataset_argument():
    """Read `--dataset` from the command line and take it out of sys.argv, so each script only sees its own arguments."""
    parser = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    parser.add_argument("--dataset", choices=DATASETS, default=DEFAULT_DATASET)
    options, others = parser.parse_known_args()
    sys.argv[1:] = others
    return options.dataset


def reject_other_arguments():
    """Stop if anything is left on the command line: a typo in --dataset must not launch (and pay for) the default dataset."""
    if sys.argv[1:]:
        raise SystemExit(f"Unknown arguments: {' '.join(sys.argv[1:])}. The only option is --dataset ({', '.join(DATASETS)})")


DATASET_KEY = take_dataset_argument()  # "harder" or "even-harder"
DATASET = DATASETS[DATASET_KEY]["name"]  # its name in LangSmith
DATASET_DESCRIPTION = DATASETS[DATASET_KEY]["description"]


def load(name):
    """Read one of the JSON files of the chosen dataset."""
    return json.loads((DATA / "evals" / DATASETS[DATASET_KEY]["folder"] / name).read_text(encoding="utf-8"))


claims = load("claims.json")
labels = {decision["claim_id"]: decision for decision in load("decisions.json")}
policies = {policy["policy_id"]: policy for policy in load("policies.json")}
policy_wording = (DATA / "policy_wording.md").read_text(encoding="utf-8")


def expected_output(claim):
    """What goes in the dataset as the right answer for a claim: the handler's decision, and the facts it needs, if any."""
    label = labels[claim["claim_id"]]
    expected = {"decision": label["decision"], "payout": label["payout"], "reason": label["reason"]}
    if label["needs"]:
        expected["needs"] = label["needs"]
    return expected


def is_tiny(claim):
    """True for the 5 claims kept when TINY = True."""
    return labels[claim["claim_id"]]["tiny"]


def show_claims_to_run():
    """Print how many claims this run uses, and how many of them the handlers approved, declined and referred."""
    chosen = [claim for claim in claims if is_tiny(claim)] if TINY else claims
    decisions = [labels[claim["claim_id"]]["decision"] for claim in chosen]
    print(f"Running {len(chosen)} claims of {DATASET_KEY} (TINY = {TINY})")
    print("Right answers: " + ", ".join(f"{decisions.count(name)} {name}" for name in ("approve", "decline", "refer")) + "\n")
