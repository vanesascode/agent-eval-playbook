# Experiment 7: several agents at once, and a person who decides on the high payments

English | [Español](README_ES.md) | [Main guide](../../README.md)

It puts the two previous ones together: the agent of [experiment 5](../5-graph_agent_human_approval/README.md), which stops if a payment needs a person, and the dispatcher of [6](../6-graph_parallel_agents/README.md), which works several claims at once. If you don't know them, start there.

```
list_claims → work_claim (claim 1) → paid                           ┐
            → work_claim (claim 2) → over $1,000: it waits          ├→ summary
            → work_claim (claim 3) → declined or referred           ┘
                                          ⋮
                  tomorrow: a person approves claim 2 (it is paid) or rejects it (it isn't)
```

**The key idea: each claim has its own thread** (`thread_id`), where its steps are saved. It's like giving each case its own folder: one can stay open on Dana's desk while the others are closed. With a single folder for all of them, the first claim to wait would leave the whole batch unfinished.

That changes three things:

- **Waiting doesn't hold up the rest.** A claim that needs a person leaves its place to the next one.
- **A failure doesn't start from scratch.** In 6, a claim that fails repeats all its calls to the model. Here it goes on from its last saved step.
- **A crash doesn't lose the batch.** When you resume it, only what was missing is worked.

## Why it matters in a business

The agents finish 25 cases in seconds, but a person doesn't review them that fast. The bottleneck is no longer the machine: it's the queue of approvals. So it's worth asking:

- How many cases will reach a person? `needs_approval` tells you how many are waiting for an approval. Add the ones the agent refers (`refer`), because a person decides those too.
- Is the limit in the right place? If the person approves nearly everything, perhaps it can go up. If they reject a lot, the agent needs to improve. `person_approved` tells you.

## Set it up

It uses the same database as experiment 5, with the same `DATABASE_URL`: [how to set it up](../5-graph_agent_human_approval/README.md#set-it-up). It keeps its own things apart, in the `agent_evals_parallel` schema.

Every command is run from the `experiments` folder.

## Run it

It calls the model, so it costs money. Start with `TINY = True` (5 claims):

```
uv run python 7-graph_parallel_agents_human_approval/run_langsmith.py
```

The first thing you see is the name of the batch, for example `3fa9c2d1`. The batch is kept in your database, not in LangSmith: LangSmith only gets it at the end, to score it. If the program is cut short, or a claim fails, finish it with that name. If you have lost it, `review_claims.py` lists the latest batches: the ones with fewer `SCORED` than `CLAIMS` are not finished.

```
uv run python 7-graph_parallel_agents_human_approval/run_langsmith.py --resume 3fa9c2d1
```

Use the same `--dataset` and the same `TINY` as when you launched it. With another model it won't let you: the scores would mix the work of both. If the batch is still running in another window, it won't let you either. A resumed batch has no scores of time and no timeline, because they would only show a part of the work.

`MAX_CONCURRENCY`, at the top of the file, is how many claims are worked at once.

## Decide on the claims that are waiting

It's free, because it doesn't call the model. With nothing after it, it lists the latest batches. With the name of a batch, it shows which claims are waiting and why the agent approved them:

```
uv run python 7-graph_parallel_agents_human_approval/review_claims.py
uv run python 7-graph_parallel_agents_human_approval/review_claims.py 3fa9c2d1
```

To decide, write the name of one or more claims, and the person's. To reject, a reason is needed:

```
uv run python 7-graph_parallel_agents_human_approval/review_claims.py CLM-1317-3fa9c2d1 --approve "Dana"
uv run python 7-graph_parallel_agents_human_approval/review_claims.py CLM-1317-3fa9c2d1 --reject "Dana" --reason "The receipt is missing"
```

- **The first decision counts.** If two people decide the opposite at once, the second one is told who got there first.
- **If the program is cut short between the approval and the payment**, the batch usually shows it as `Half done`. Finish it with `--finish`, without another approval. If it still shows as waiting, decide again: the first decision is the one that counts.
- **The decision is noted in LangSmith**, with [`create_feedback`](../../README.md#add-a-score-by-hand-create_feedback): it's the claim's `person_approved` score, 1 if it was approved and 0 if it was rejected, with the name and the reason. Its average tells you on what share of the high payments the person agreed with the agent. It doesn't change the other scores, which are about the agent. If LangSmith fails, the decision is valid all the same, and you can send it later with `--send`. If the batch wasn't scored yet, it is sent on its own when you finish it with `--resume`.

```
uv run python 7-graph_parallel_agents_human_approval/review_claims.py 3fa9c2d1 --send
```

## Compare it

```
uv run python compare_experiments_from_langsmith.py 5-graph_agent_human_approval 7-graph_parallel_agents_human_approval
```

Compare it with 5, because it's the same agent. Expect similar decisions and a similar cost: what goes down is the time of the batch, `seconds_per_run`. Experiment 5 doesn't have that score, because it goes one by one; work it out as `seconds_per_claim` times the number of claims.

## Test it for free

This test uses made-up answers instead of the model, and sends nothing to LangSmith. It uses your database, and deletes what it has saved at the end:

```
uv run python 7-graph_parallel_agents_human_approval/check_batch.py
```

Among other things, it checks that the claims that wait don't hold up the rest, that no work is repeated after a failure or a crash, that a rejected claim isn't paid, that nothing is paid twice, and that every decision reaches LangSmith (a made-up one). Every line has to say `PASS`. The `failed` messages are normal: it fails on purpose.

## A detail that matters: who does the saving

The part of LangGraph that saves the steps in Postgres (`PostgresSaver`) only attends to one at a time. If all the agents share it, they queue up to save. We measured it with 25 claims at once and made-up answers:

| | Time of the batch |
| --- | --- |
| One for all | 12.7 s |
| One per claim | 4.0 s |

That's why the graph in `claim_graph.py` is built once per claim. The connections are shared, 10 at most (`MAX_CONNECTIONS`, in `database.py`), because the [free plan of Supabase](https://supabase.com/docs/guides/platform/compute-and-disk) takes 15 in this mode.
