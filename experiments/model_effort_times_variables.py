"""The settings of every experiment, written once: the models and reasoning efforts, how many claims, how many repetitions.

MODELS is the list to try. Each entry is a model, as OpenRouter names it (`provider/model`), and its reasoning effort.

  - An experiment run on its own uses the FIRST entry. It is the model the whole repo is compared with.
  - run_experiment_with_various_models.py runs the experiment once for EVERY entry.

To try another model or effort, add an entry. There are no prices to write: OpenRouter returns the exact cost of every
call, and `call_cost` adds it up. Reasoning effort: none, low, medium, high, xhigh, max (depends on the model).

TINY and N_TIMES are below the models. All the experiments read them from here.

The experiment name is its folder, the model and the effort (for example `2-agent_2_tools-openai-gpt-6-luna-high`), so
you can tell the experiments apart at a glance in LangSmith. LangSmith adds a random suffix at the end.
"""

import os
import time
from pathlib import Path

from langchain_core.rate_limiters import InMemoryRateLimiter

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"

TINY = True  # True = only 5 claims, for a quicker/cheaper run; False = the 25
N_TIMES = 1  # how many times the experiment is repeated (each repetition is one experiment in LangSmith)

# The claims used when a script is run without --dataset: "harder" or "even-harder" (the list is in claims_dataset.py).
DEFAULT_DATASET = "even-harder"

# ---------------------------------------------------------------------------
# LÍMITE DE PETICIONES POR MINUTO (por qué existe todo lo que sigue)
#
# Problema: OpenRouter limita las cuentas nuevas a 20 peticiones por minuto y modelo. Nuestro experimento es secuencial
# y una llamada tarda ~1.5 s, así que hacía ~40 por minuto: pasado el minuto, OpenRouter respondía "429 Rate limit
# exceeded" y los claims fallaban sin respuesta.
#
# Solución: esperar entre llamada y llamada para no pasar de este número. 18 y no 20, para dejar margen.
# None = sin límite (prueba a quitarlo cuando la cuenta sea más antigua o tenga más saldo).
#
# Consecuencia: cada llamada tarda ~3.3 s como mínimo (60 / 18), así que el barrido completo es más lento.
# ---------------------------------------------------------------------------
MAX_REQUESTS_PER_MINUTE = 18

MODELS = [
    {"model": "openai/gpt-6-luna", "effort": "none"},
    {"model": "openai/gpt-6-luna", "effort": "low"},
    {"model": "openai/gpt-6-luna", "effort": "medium"},
    {"model": "openai/gpt-6-luna", "effort": "high"},
    # meta/muse-ember has no "none" (400 "Reasoning is mandatory..."): its lowest level is "minimal".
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
    raise SystemExit(f"{model} at {effort} is not in MODELS: add it to model_effort_times_variables.py")


_entry = selected()
MODEL = _entry["model"]
REASONING_EFFORT = _entry["effort"]


def experiment_name(script):
    """The name of the experiment in LangSmith: the folder of the script (pass `__file__`), then the model and the effort, for example `0-llm_call-openai-gpt-6-luna-none`."""
    return f"{Path(script).resolve().parent.name}-{MODEL.replace('/', '-')}-{REASONING_EFFORT}"


def call_cost(messages):
    """What OpenRouter charged, in dollars, for the model's messages. Messages that are not from the AI (system, user, tool) are ignored."""
    total = 0.0
    for message in messages:
        if message.type != "ai":
            continue
        usage = message.response_metadata.get("token_usage") or {}
        if "cost" not in usage:
            raise RuntimeError("OpenRouter did not return the cost of a call: check that the model is reached through OpenRouter (OPENROUTER_API_KEY)")
        total += usage["cost"]
    return total


class TimedRateLimiter(InMemoryRateLimiter):
    """El limitador de LangChain (InMemoryRateLimiter), que además apunta cuántos segundos ha hecho esperar.

    Por qué: la columna `speed` de la tabla tiene que medir lo que tarda el MODELO. Si no restáramos la espera del
    límite, todas las filas saldrían con ~3.3 s y no se vería que `high` es más lento que `none`.
    """

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.waited = 0.0  # segundos acumulados esperando

    def acquire(self, *, blocking=True):
        # LangChain llama a esto justo antes de cada petición al modelo: aquí es donde se espera.
        start = time.monotonic()
        try:
            return super().acquire(blocking=blocking)
        finally:
            self.waited += time.monotonic() - start

    async def aacquire(self, *, blocking=True):
        # Lo mismo para las llamadas asíncronas (ainvoke), que son las del experimento 3.
        start = time.monotonic()
        try:
            return await super().aacquire(blocking=blocking)
        finally:
            self.waited += time.monotonic() - start


# max_bucket_size=1: sin ráfagas, una petición cada 60 / MAX_REQUESTS_PER_MINUTE segundos.
# Los common.py se lo pasan a ChatOpenAI(rate_limiter=...) y LangChain lo aplica solo.
rate_limiter = (
    TimedRateLimiter(requests_per_second=MAX_REQUESTS_PER_MINUTE / 60, check_every_n_seconds=0.1, max_bucket_size=1)
    if MAX_REQUESTS_PER_MINUTE
    else None
)


def waited_so_far():
    """Segundos que el limitador ha hecho esperar hasta ahora. Se lee antes y después de una llamada: la resta es lo que esperó esa llamada."""
    return rate_limiter.waited if rate_limiter else 0.0
