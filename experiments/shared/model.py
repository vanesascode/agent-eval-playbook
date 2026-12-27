"""The connection with the model, through OpenRouter: how to call it, what it costs and how long it is made to wait."""

import os
import time
from contextlib import contextmanager
from contextvars import ContextVar

from langchain_core.rate_limiters import InMemoryRateLimiter
from langchain_openai import ChatOpenAI
from openai import DefaultAsyncHttpxClient, DefaultHttpxClient

from shared.settings import MAX_REQUESTS_PER_MINUTE, MODEL, OPENROUTER_BASE_URL, REASONING_EFFORT


class CallMeter:
    """What is measured while a claim is worked."""

    def __init__(self):
        self.waited = 0.0  # seconds that OUR limiter (below) has made it wait
        self.replies_429 = 0  # times that OpenRouter has answered "429 Too Many Requests"
        self.seconds = 0.0  # seconds it took, without that wait. It is known at the end


# The meter of the claim that is being worked. It is a ContextVar and not a normal variable because experiment 6 works several
# claims at once: with a ContextVar each claim sees its own meter, and one does not add up the waiting of the others.
_current_meter = ContextVar("current_meter", default=None)


@contextmanager
def measure_calls():
    """A stopwatch for the calls to the model made inside the `with`.

        with measure_calls() as meter:
            result = agent.invoke(...)
        meter.seconds, meter.replies_429
    """
    outer, meter, start = _current_meter.get(), CallMeter(), time.time()
    token = _current_meter.set(meter)
    try:
        yield meter
    finally:
        _current_meter.reset(token)
        meter.seconds = time.time() - start - meter.waited
        if outer:  # one `with` inside another: the outer one counts this too
            outer.waited += meter.waited
            outer.replies_429 += meter.replies_429


def note_wait(seconds):
    """Add the wait for our limiter to the claim that is being worked."""
    if meter := _current_meter.get():
        meter.waited += seconds


def note_reply(response):
    """Count the reply if it is a 429. ChatOpenAI tries again by itself (max_retries) without saying so: this is the only way to know."""
    if response.status_code == 429 and (meter := _current_meter.get()):
        meter.replies_429 += 1


async def note_reply_async(response):
    note_reply(response)


class TimedRateLimiter(InMemoryRateLimiter):
    """LangChain's limiter (InMemoryRateLimiter), which also notes how many seconds it has made us wait.

    Why: the `seconds_per_claim` score has to measure what the MODEL takes. If we did not subtract the wait for the
    limit, every row would show ~3.3 s and we would not see that `high` is slower than `none`.
    """

    def acquire(self, *, blocking=True):
        # LangChain calls this right before each request to the model: this is where the waiting happens.
        start = time.monotonic()
        try:
            return super().acquire(blocking=blocking)
        finally:
            note_wait(time.monotonic() - start)

    async def aacquire(self, *, blocking=True):
        # The same for asynchronous calls (ainvoke), which are the ones in experiment 4.
        start = time.monotonic()
        try:
            return await super().aacquire(blocking=blocking)
        finally:
            note_wait(time.monotonic() - start)


# max_bucket_size=1: no bursts, one request every 60 / MAX_REQUESTS_PER_MINUTE seconds.
# build_llm gives it to ChatOpenAI(rate_limiter=...) and LangChain applies it by itself.
rate_limiter = (
    TimedRateLimiter(requests_per_second=MAX_REQUESTS_PER_MINUTE / 60, check_every_n_seconds=0.1, max_bucket_size=1)
    if MAX_REQUESTS_PER_MINUTE
    else None
)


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
        # If a call fails (a 429, a dropped connection, an error 500), the OpenAI library makes that same call again, up to 5 times.
        max_retries=5,
        # They only serve to look at each reply and count the 429s.
        http_client=DefaultHttpxClient(event_hooks={"response": [note_reply]}),
        http_async_client=DefaultAsyncHttpxClient(event_hooks={"response": [note_reply_async]}),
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
