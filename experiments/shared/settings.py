"""The settings of every experiment, written once: the models and reasoning efforts, how many claims, how many repetitions.

MODELS is the list to try. Each entry is a model, as OpenRouter names it (`provider/model`), and its reasoning effort.

  - An experiment run on its own uses the FIRST entry. It is the model the whole repo is compared with.
  - run_experiment_with_various_models.py runs the experiment once for EVERY entry.

To try another model or effort, add an entry. There are no prices to write: OpenRouter returns the exact cost of every
call, and `call_cost` (model.py) adds it up. Reasoning effort: none, low, medium, high, xhigh, max (depends on the model).

TINY, N_TIMES and DEFAULT_DATASET are here too. All the experiments read them from this file.

The experiment name is its folder, the model and the effort (for example `3-agent_calculator-openai-gpt-6-luna-high`), so
you can tell the experiments apart at a glance in LangSmith. LangSmith adds a random suffix at the end.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(override=True)  # the keys in .env. This file is the first one that every script imports

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"

TINY = True  # True = only 5 claims, for a quicker/cheaper run; False = the 25
N_TIMES = 1  # how many times the experiment is repeated (each repetition is one experiment in LangSmith)

# The claims used when a script is run without --dataset: "harder" or "even-harder" (the list is in claims.py).
DEFAULT_DATASET = "harder"

# ---------------------------------------------------------------------------
# LIMIT OF REQUESTS PER MINUTE (why it exists; the one that waits is TimedRateLimiter in model.py)
#
# Problem: OpenRouter limits new accounts to 20 requests per minute and model. Our experiment is sequential and a
# call takes ~1.5 s, so it made ~40 per minute: after the first minute, OpenRouter answered "429 Rate limit
# exceeded" and the claims failed with no answer.
#
# Solution: wait between one call and the next so as not to go over this number. 18 and not 20, to leave a margin.
# None = no limit (try removing it when the account is older or has more credit).
#
# Experiment 6 works several claims at once, and with this limit it saves hardly any time: all its agents share the 18 calls. To see
# the difference, set it to None. OpenRouter's documentation says that paid models have no fixed limit (the 20 are for the free ones),
# so it may no longer be needed. The replies_429 score tells you: if it is 0 or almost, you can leave it at None.
#
# Consequence: each call takes at least ~3.3 s (60 / 18), so running all the models is slower.
# ---------------------------------------------------------------------------
MAX_REQUESTS_PER_MINUTE = 18

MODELS = [
    {"model": "openai/gpt-6-luna", "effort": "none"},
    {"model": "openai/gpt-6-luna", "effort": "low"},
    {"model": "openai/gpt-6-luna", "effort": "medium"},
    {"model": "openai/gpt-6-luna", "effort": "high"},
    {"model": "meta/muse-ember", "effort": "minimal"},
    {"model": "meta/muse-ember", "effort": "low"},
    {"model": "meta/muse-ember", "effort": "medium"},
    {"model": "meta/muse-ember", "effort": "high"},
]


def selected():
    """The entry this run uses: the one named by the MODEL and REASONING_EFFORT environment variables (the batch script sets them), or else the first."""
    model, effort = os.getenv("MODEL"), os.getenv("REASONING_EFFORT")
    if model is None and effort is None:
        return MODELS[0]
    for entry in MODELS:
        if entry["model"] == model and entry["effort"] == effort:
            return entry
    raise SystemExit(f"{model} at {effort} is not in MODELS: add it to shared/settings.py")


_entry = selected()
MODEL = _entry["model"]
REASONING_EFFORT = _entry["effort"]


def experiment_name(script):
    """The name of the experiment in LangSmith: the folder of the script (pass `__file__`), then the model and the effort, for example `1-llm_call-openai-gpt-6-luna-none`."""
    return f"{Path(script).resolve().parent.name}-{MODEL.replace('/', '-')}-{REASONING_EFFORT}"
