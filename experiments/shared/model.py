"""The connection with the model, through OpenRouter: how to call it, what it costs and how long it is made to wait."""

import os
import time

from langchain_core.rate_limiters import InMemoryRateLimiter
from langchain_openai import ChatOpenAI

from shared.settings import MAX_REQUESTS_PER_MINUTE, MODEL, OPENROUTER_BASE_URL, REASONING_EFFORT


class TimedRateLimiter(InMemoryRateLimiter):
    """LangChain's limiter (InMemoryRateLimiter), which also notes how many seconds it has made us wait.

    Why: the `speed` column of the table has to measure what the MODEL takes. If we did not subtract the wait for the
    limit, every row would show ~3.3 s and we would not see that `high` is slower than `none`.
    """

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.waited = 0.0  # total seconds spent waiting

    def acquire(self, *, blocking=True):
        # LangChain calls this right before each request to the model: this is where the waiting happens.
        start = time.monotonic()
        try:
            return super().acquire(blocking=blocking)
        finally:
            self.waited += time.monotonic() - start

    async def aacquire(self, *, blocking=True):
        # The same for asynchronous calls (ainvoke), which are the ones in experiment 3.
        start = time.monotonic()
        try:
            return await super().aacquire(blocking=blocking)
        finally:
            self.waited += time.monotonic() - start


# max_bucket_size=1: no bursts, one request every 60 / MAX_REQUESTS_PER_MINUTE seconds.
# build_llm gives it to ChatOpenAI(rate_limiter=...) and LangChain applies it by itself.
rate_limiter = (
    TimedRateLimiter(requests_per_second=MAX_REQUESTS_PER_MINUTE / 60, check_every_n_seconds=0.1, max_bucket_size=1)
    if MAX_REQUESTS_PER_MINUTE
    else None
)


def waited_so_far():
    """Seconds the limiter has made us wait so far. It is read before and after a call: the difference is how long that call waited."""
    return rate_limiter.waited if rate_limiter else 0.0


def build_llm(**options):
    """The model of settings.py. `options` are extra ones for ChatOpenAI, for an experiment that needs them."""
    return ChatOpenAI(
        model=MODEL,
        base_url=OPENROUTER_BASE_URL,
        api_key=os.getenv("OPENROUTER_API_KEY"),
        reasoning_effort=REASONING_EFFORT,
        # Wait between calls so as not to go over MAX_REQUESTS_PER_MINUTE (OpenRouter's limit for new accounts, error 429).
        # Explained in settings.py.
        rate_limiter=rate_limiter,
        timeout=120,
        max_retries=5,
        **options,
    )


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
