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
# LIMIT OF REQUESTS PER MINUTE (a brake of our own; the one that waits is TimedRateLimiter in model.py)
#
# None = no limit, which is how it is now. If you get many "429 Too Many Requests" replies, set it to 18.
#
# Why it exists: with a new account, OpenRouter stopped us at 20 requests per minute and model, and the claims failed with no answer.
# With 18 (not 20, to leave a margin) the program waits between one call and the next so as not to go over that number.
#
# Why it is off: we no longer needed it. On December 27, 2026, 25 claims at once (64 calls in 8 seconds) got no 429 at all. That was
# one run with one model, so your account may be different: look at the replies_429
# score and at the claims that failed (their 429s are not in that score, but they are in the summary that experiments 6 and 7 print).
#
# What it costs to turn it on: each call takes at least ~3.3 s (60 / 18), and experiments 6 and 7 save hardly any time, because all their
# agents share the 18 calls.
# ---------------------------------------------------------------------------
MAX_REQUESTS_PER_MINUTE = None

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
