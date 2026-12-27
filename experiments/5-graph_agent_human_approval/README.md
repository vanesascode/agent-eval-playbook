# Experiment 5: a graph that stops for a person's approval

English | [Español](README_ES.md) | [Main guide](../../README.md)

Every command is run from the `experiments` folder.

The agent in experiment 5 works with the same calculator as number 3, but it is written as a LangGraph graph: a series of connected steps. After each step it saves its state (a *checkpoint*) in a Postgres database in [Supabase](https://supabase.com), which has a free plan.

```
agent ⇄ tools → decide → approves over $1,000? ─ yes → approval (waits for a person) → pay
                                               └ no  → pay
```

If it is `refer` or `decline`, it ends after `decide`, with nothing paid. The payments aren't real: each one is just a row in a table.

This brings two things the others don't have. **It really stops** when a person has to approve, and it can wait for hours or days. And **if the program is cut short**, it goes on from the last step saved.

## Set it up

1. Create a project in Supabase, with a password of letters and numbers only. One you already have will do too: everything is saved in a schema of its own, `agent_evals`.
2. Click **Connect**, then **Direct**, and choose **Session pooler**. Copy the address and put your password where it says `[YOUR-PASSWORD]`.
3. Paste it in your `.env`, in `DATABASE_URL`.

The tables are created automatically. A free project pauses after a week without use; if it doesn't connect, check it in Supabase.

## Run it and compare it

```
uv run python 5-graph_agent_human_approval/run_langsmith.py --dataset harder
uv run python compare_experiments_from_langsmith.py 3-agent_calculator 5-graph_agent_human_approval --dataset harder
```

The score is given at `decide`, so a claim counts even if it is left waiting for approval. `harder` is the dataset with the most high payouts: 12 of 25, against 5 in `even-harder`.

When it finishes, the [confusion matrix](../../README.md#your-first-evaluation) opens in the browser.

**Compare it with number 3, and expect similar scores.** The agent knows the same: saving the steps gives it no new information. If they are similar, that's a good sign: you have added pauses and recovery without making the decisions worse. `seconds_per_claim` includes the time it takes to save to the database.

## See the claims that are waiting, and approve them

The first command lists the ones that are waiting, the second shows the steps saved for one of them, and the third approves it and pays it.

```
uv run python 5-graph_agent_human_approval/show_checkpoints.py
uv run python 5-graph_agent_human_approval/show_checkpoints.py CLM-1317-3fa9c2d1
uv run python 5-graph_agent_human_approval/show_checkpoints.py CLM-1317-3fa9c2d1 --approve "Dana"
```

Approving and paying are two steps. If the program is cut short right between them, the approval is saved but the claim isn't paid. The list shows it apart, as `NOT PAID`, and it is finished like this, without approving it again:

```
uv run python 5-graph_agent_human_approval/show_checkpoints.py CLM-1317-3fa9c2d1 --finish
```

None of them calls a model. Each claim has a different code in every run, so that the agent doesn't see what it answered the time before. In LangSmith it is the `thread_id` field of the answer.

## Check that it holds up

The scores don't tell you whether the agent stops when it should, or survives a crash. This test does, with made-up answers in place of the model, so it's free:

```
uv run python 5-graph_agent_human_approval/check_durability.py
```

It checks that it only stops over \$1,000, that it goes on where it was after the program is killed, that a payment cut short can be finished, and that it never pays twice. Every line has to say `PASS`. It uses your database, and deletes what it saved when it finishes.

## If you take it to production: a table of your own for the runs

There are five tables in `agent_evals`. `payments` is ours, and the other four (`checkpoints`, `checkpoint_blobs`, `checkpoint_writes` and `checkpoint_migrations`) are created by LangGraph. The data of a claim is related by its `thread_id`, but no table has a single row per run, and there are no foreign keys. The database wouldn't prevent, for example, a payment for a run that doesn't exist.

For this repo it's enough. In production, create a table of your own, for example `claim_runs`, with one row per run, and make `payments` point to it with a foreign key:

```
claim_runs (thread_id, claim_id, status, created_at, decided_at, approved_at, approved_by, updated_at)
    ↑
payments (thread_id → claim_runs, amount, paid_at)
```

That way only a run that exists can be paid, and finding out which claims are waiting for approval is a simple query to your own table, without depending on how LangGraph stores its data inside. Don't change LangGraph's tables: an update of the library could fail.

**Keep the dates in your table too.** In LangGraph's tables they are hard to find: `checkpoints` has it inside a JSON, and `checkpoint_writes` and `checkpoint_blobs` have none.

| Column | What it's for |
| --- | --- |
| `created_at` | When the claim came in |
| `decided_at` | When the agent decided |
| `approved_at` and `approved_by` | When it was approved, and by whom |
| `updated_at` | The last change |
| `paid_at` (in `payments`) | When it was paid |

With them you can answer what matters to the business: how long a customer waits for someone to approve, or which claims have been stuck for more than 24 hours. Two tips:

- **Use `TIMESTAMPTZ`, not `TIMESTAMP`.** It stores the exact moment, with no confusion between local time and UTC.
- **Let the database set the creation time**, with `DEFAULT now()`, as `paid_at` already does in this repo.

In the meantime, this query gets the date of each checkpoint. Run it in Supabase's SQL Editor; it only reads:

```sql
SELECT thread_id,
       metadata->>'step' AS step,
       (checkpoint->>'ts')::timestamptz AS saved_at
FROM agent_evals.checkpoints
ORDER BY saved_at;
```

Don't use it to find out when something was written in `checkpoint_writes`: those rows hang from an earlier checkpoint. An approval, for example, would show the time when the wait began.

**Decide how long you keep the data.** LangGraph adds rows and doesn't delete the old ones. It's useful as a history, but the tables grow with every run.
