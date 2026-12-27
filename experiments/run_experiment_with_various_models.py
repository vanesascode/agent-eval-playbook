# Runs the same experiment with several models and reasoning efforts, one after another.
# Each combination is one more experiment in LangSmith (with N_TIMES repetitions), and the table is shown with:
#   uv run python compare_experiments_from_langsmith.py --models
#
# Usage (from experiments/):  uv run python run_experiment_with_various_models.py 1-llm_call
#                             uv run python run_experiment_with_various_models.py 3-agent_calculator
#                             uv run python run_experiment_with_various_models.py 4-agent_calculator_rag --dataset even-harder
# The argument is the folder of the experiment. Its run_langsmith.py is run.
# --dataset chooses the dataset (harder or even-harder); without it, DEFAULT_DATASET in shared/settings.py.
#
# They are run one at a time, not all at once, so as not to hit the request limits of the API.
# The models and reasoning efforts are in shared/settings.py:
# the experiment is run once for each entry in MODELS. To try another one, add an entry there.

import os
import subprocess
import sys
from pathlib import Path

from shared.claims import DATASET_KEY
from shared.colors import style
from shared.settings import MODELS

SCRIPT = "run_langsmith.py"


def run_all(folder):
    folder = Path(__file__).parent / folder
    script = folder / SCRIPT
    if not script.exists():
        raise SystemExit(f"No {SCRIPT} found in {folder}")

    for entry in MODELS:
        model, reasoning = entry["model"], entry["effort"]
        # The experiment looks up the model and the reasoning in MODELS. OpenRouter gives the cost, so there are no prices to pass.
        env = {
            **os.environ,
            "MODEL": model,
            "REASONING_EFFORT": reasoning,
            "NO_PLOTS": "1",  # do not open a browser tab with the confusion matrix on every run
        }
        print(style(f"\n=== {folder.name}: {model} at {reasoning}, dataset {DATASET_KEY} ===", "title"), flush=True)
        # check=False: if a combination fails (for example, an effort the model does not accept), the others still run.
        result = subprocess.run([sys.executable, script.name, "--dataset", DATASET_KEY], cwd=folder, env=env)
        if result.returncode != 0:
            print(style(f"!! {model} at {reasoning} failed (exit code {result.returncode}), going on with the next one", "bad"), flush=True)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Pass the experiment folder, for example: uv run python run_experiment_with_various_models.py 1-llm_call")
    run_all(sys.argv[1])
