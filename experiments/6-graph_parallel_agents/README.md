# Experiment 6: several agents at once

English | [Español](README_ES.md) | [Main guide](../../README.md)

This is the agent of experiment 3, unchanged, working several claims at the same time. A LangGraph graph with no model, the *dispatcher*, hands them out:

```
list_claims → work_claim (claim 1) ┐
            → work_claim (claim 2) ├→ summary
            → work_claim (...)     ┘
```

- **`Send`** starts `work_claim` once for each claim. Each one has its own agent, and they don't talk to each other. The course this experiment comes from calls it a *swarm*.
- **`max_concurrency`** is how many work at once, at most. When one finishes, the next claim starts.
- **`summary`** runs once, when all of them have finished. It counts the decisions, the failures, the cost and the time. It doesn't say what is right: LangSmith does that, because in real life there is no answer key.

## Why it matters to a business

Real work arrives in batches: a morning's claims, a month's invoices or a queue of support tickets.

**Time and cost.** Several agents at once finish the batch much sooner, but each claim costs the same: it makes the same calls to the model. If all of them fit at once, the batch takes about as long as its slowest claim, instead of the sum of them all.

**The bottlenecks** are hardly ever in LangGraph, but in what is around the agents:

- The model provider's limits on requests and tokens per minute.
- The connections and locks of the database, or the company's internal APIs.
- The people who check afterwards: audits, exceptions and approvals.

**The practical question:** which batch processes in your company would gain the most from taking minutes instead of hours, without bringing down the systems they depend on?

Scaling with agents is cheap to program, but expensive or fragile if you don't respect the limits of your infrastructure.

## Run it

Every command is run from the `experiments` folder.

**1. Check that there is no limit of requests per minute.** In `shared/settings.py` it has to say `MAX_REQUESTS_PER_MINUTE = None`, which is how it comes. With the limit on, the calls of all the agents go out one by one, and working several claims at once saves hardly any time. [What this limit is](#the-limit-of-requests-per-minute).

**2. Start small**, with `TINY = True` (5 claims):

```
uv run python 6-graph_parallel_agents/run_langsmith.py
```

**3. If it goes well**, set `TINY = False` to work all 25. Run it with `MAX_CONCURRENCY = 5`, at the top of `6-graph_parallel_agents/run_langsmith.py`, and then with 25.

When it finishes, two tabs open in the browser by themselves. One is the [confusion matrix](../../README.md#your-first-evaluation), as in the other experiments. The other is the timeline of the batch, with a bar for each claim: when it starts, when it ends and how long it takes. This is an example with made-up times:

![Example of the timeline: 25 claims, 5 at once, in 40 seconds](../../docs/images/timeline.png)

Look down any moment in time: it never crosses more than 5 bars, because `MAX_CONCURRENCY` is 5. As soon as one ends, the next one starts. With `N_TIMES` above 1, a timeline opens for each repetition.

In LangSmith the whole batch is a single trace, called `Batch with 5 at once`, and its waterfall view shows the same with every call inside.

## Compare it

```
uv run python compare_experiments_from_langsmith.py 3-agent_calculator 6-graph_parallel_agents
```

Expect similar decisions and a similar cost: it's the same agent. What changes is the time. With made-up numbers, for 25 claims:

| | `seconds_per_claim` | `seconds_per_run` |
| --- | --- | --- |
| One by one | 8 | 200 |
| 5 at once | 8 | about 40 |
| 25 at once | 8 | what the slowest one takes |

Experiment 3 has no `seconds_per_run`. As it goes one by one, it's about `seconds_per_claim` times the number of claims.

To compare 5 at once with 25, use the full names of the two runs: both start with `6-graph_parallel_agents`. LangSmith saves how many there were in the `max_concurrency` field of the experiment.

**How to know if there are too many agents:** look at the `Problems` line that the terminal prints at the end of the batch. It counts the 429 replies, the claims started again and the ones that failed. The `replies_429` and `retried_claims` scores leave out the claims that failed for good.

- If all of them are 0, there is room for more.
- If there are 429 replies but no failures, it works, but you are close to the limit. `seconds_per_claim` will probably have gone up.
- If claims fail, there are too many at once: lower `MAX_CONCURRENCY`.

## What happens when something fails: the retries

There are two layers of retries, one inside the other. An agent makes several calls to the model for each claim:

| | `max_retries=5` | `RetryPolicy(max_attempts=3)` |
| --- | --- | --- |
| What it repeats | A single call to the model | The whole claim, from the beginning |
| Who does it | The OpenAI library | LangGraph |
| When | As soon as a call fails | When a call still fails after its 5 retries |
| How many times | 5 retries, on top of the first try | 3 attempts in total, counting the first |
| Where it is | `shared/model.py`, for all the experiments | `graph.py`, only in this one |

**An example.** The agent makes three calls for a claim, and the third one gets a 429:

1. `max_retries` waits a little and makes only the third call again. If it works, the agent doesn't even notice. This solves almost every case.
2. If it still fails after 5 retries, the claim ends with an error. `RetryPolicy` waits about half a second and starts it again from the first call.
3. If the third attempt fails too, the claim is noted as failed and the others go on. Without that step, `give_up`, a single claim would make you lose the whole batch.

**Repeating a claim has two consequences.** The calls of the failed attempt are paid for, and `llm_cost` doesn't include them. And the claim could be decided twice: here `record_decision` only accepts the first decision. In a real system, make sure that repeating a step can never pay twice.

## The limit of requests per minute

Every time an agent asks the model something, it sends a **request** over the internet to OpenRouter, the service that gives us access to the models. A single claim needs several. So that nobody overloads it, a service like that can accept only so many requests per minute from each customer. To the ones over the limit it replies with an error, **429 Too Many Requests**, which means "you are going too fast, try again later".

There are two ways to deal with it, and this repo has both:

- **Before: go slower, so that the error doesn't come.** This is `MAX_REQUESTS_PER_MINUTE`, in `shared/settings.py`. It's a brake of our own, not OpenRouter's, and it comes turned off (`None`). If you set it to 18, the program lets out one request every 3.3 seconds or so, and the others wait their turn.
- **After: if the error comes all the same, wait and try again.** Those are the retries of the previous section.

**Why it's off.** All the agents would share the brake. It's like opening five checkouts in a supermarket with a single door that lets in one customer every 3.3 seconds: four of them are nearly always empty. Without it, only the retries protect you. In our test, 25 claims at once got no 429 at all.

**How to know if you need it.** Look at the `Problems` line of the summary: it says how many times OpenRouter replied with a 429, also on the claims that failed. If it's 0 or almost, you can go on without the brake. If it's high, which can happen with a new account, lower `MAX_CONCURRENCY` or turn the brake on with `MAX_REQUESTS_PER_MINUTE = 18`.

## Test it for free

This test uses a made-up agent in place of the model, and sends nothing to LangSmith:

```
uv run python 6-graph_parallel_agents/check_parallel.py --plot
```

It checks that there are never more claims at once than the maximum, that a claim with a 429 is tried again and that one failure doesn't lose the batch. Every line has to say `PASS`. With `--plot` it also opens the timeline, which looks like this:

![Example of the timeline with retries: CLM-3 is answered on its second attempt and CLM-7 fails three times](../../docs/images/timeline_retries.png)

`CLM-3` fails once (yellow) and is answered on its second attempt (green). `CLM-7` fails all three (the last one, in red) and is noted as failed. The gap between two bars of the same claim is the wait before trying again.

## What it doesn't do: wait for a person

This experiment doesn't save its steps, so it has no `thread_id`: the whole batch is a single run. If the program is cut short, it has to start again. And it couldn't stop for a person's approval, because a single claim waiting would leave the whole batch unfinished.

For that, each claim needs its own thread, as in [experiment 5](../5-graph_agent_human_approval/README.md). [Experiment 7](../7-graph_parallel_agents_human_approval/README.md) puts the two together.
