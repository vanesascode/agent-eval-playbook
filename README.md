# agent-eval-playbook

English | [Español](README_ES.md)

When you build an AI agent, trying it by hand a couple of times doesn't tell you whether it works well, or whether your last change made it better. To know that, you need an evaluation (an *eval*): you give the agent a fixed list of cases whose right answer is already known, and measure how many it gets right.

This repo is a complete example of how to do it. The case is a travel insurance company: the agent reads a claim and decides whether to approve it (`approve`), decline it (`decline`) or pass it to a person (`refer`). If it approves the claim, it also works out how much to pay. We then compare its answer with the one a human claims handler gave.

## The experiments

There are five versions of the agent. Each one adds a single thing to a simpler one, so you can see what each piece contributes.

| Folder | What it tests |
| --- | --- |
| `1-llm_call` | A single question to the model, with no agent and no tools |
| `2-agent_basic` | An agent with a tool to record its decision |
| `3-agent_calculator` | The previous one, plus a payout calculator |
| `4-agent_calculator_rag` | The previous one, plus a memory where it can look up facts (RAG) |
| `5-graph_agent_human_approval` | Number 3, without the memory, built with LangGraph: it saves every step and stops if a person has to approve |

**The folder name is the name of the experiment.** It's the one you use in every command, and also the one that appears in LangSmith.

## Set up the repo

1. Copy `.env.example` as `.env` and fill in your keys. You need one from [OpenRouter](https://openrouter.ai), with credit, to call the models, and one from [LangSmith](https://smith.langchain.com), the platform where the results are saved.
2. Install the dependencies with `uv sync`.
3. Go into the `experiments` folder. **Every command in this guide is run from there.**

```
cd experiments
```

## Your first evaluation

Each run calls a paid model. To spend as little as possible while you try things out, open `shared/settings.py` and set `TINY = True` (it uses 5 claims instead of 25) and `N_TIMES = 1` (a single repetition).

Then run the simplest experiment:

```
uv run python 1-llm_call/run_langsmith.py
```

The script uploads the claims to LangSmith, asks the model for a decision on each one and compares it with the handler's. When it finishes, the terminal shows the claims it got wrong and the average scores. The details of each case are saved in LangSmith.

The other experiments are run the same way, changing the folder.

## Choose the claims

There are two sets of 25 claims (*datasets*), `harder` and `even-harder`. If you don't say anything, the one set in `DEFAULT_DATASET`, in `shared/settings.py`, is used. To use another one in a single command, add `--dataset`.

- **`harder`**: its claims can be settled with the policy and what the customer says.
- **`even-harder`**: it's more difficult. In 19 of its claims a fact is missing, such as what kind of device a "Halden Arc" is or when a storm was announced. It's the right one for experiment 4, the only one that can look those facts up.

```
uv run python 4-agent_calculator_rag/run_langsmith.py --dataset even-harder
```

The option works the same way in every command in this guide.

## Compare experiments

Suppose you want to know whether the payout calculator improves the agent. First run both experiments, without it and with it:

```
uv run python 2-agent_basic/run_langsmith.py
uv run python 3-agent_calculator/run_langsmith.py
```

Then compare them:

```
uv run python compare_experiments_from_langsmith.py 2-agent_basic 3-agent_calculator
```

You get a table with one row per experiment and one column per score. This is a shortened version, with made-up numbers:

```
                     accuracy  cost_of_mistakes  llm_cost
2-agent_basic            0.60            2100.0     0.020
3-agent_calculator       0.88             350.0     0.025
```

Here the calculator would have been worth it: the agent gets more claims right and its mistakes cost much less, in exchange for spending a little more on the model.

You can compare more than two experiments at once. For example, the first three:

```
uv run python compare_experiments_from_langsmith.py 1-llm_call 2-agent_basic 3-agent_calculator
```

Comparing uses the same default dataset as running, the one in `DEFAULT_DATASET`. If you ran the experiments with `--dataset`, use the same option when you compare. And if you ran one with 5 claims and another with 25, only the ones both answered are scored.

### If you have run the same experiment several times

This is normal: you run `3-agent_calculator` today, change the model, and run it again tomorrow. LangSmith doesn't delete the earlier result, it keeps both. So when you write `3-agent_calculator` to compare, which of the two is used?

**The most recent one is always used.** If you ran it with several repetitions (`N_TIMES`), they are all averaged. If that's the one you want, you don't need to know anything else and can skip the rest of this section.

If you want another one, you have to write more of its name. To see the names of all your saved results, run this command with nothing after it (or with `--dataset`, to see the ones for another dataset):

```
uv run python export_rationales_from_langsmith.py
```

Imagine you get these three:

```
3-agent_calculator-openai-gpt-6-luna-none-b0b83a5a      (Monday)
3-agent_calculator-openai-gpt-6-luna-none-71c2e9d4      (Tuesday)
3-agent_calculator-meta-muse-ember-high-3fa90c18        (Wednesday)
```

The name has the experiment, the model (`openai-gpt-6-luna`), its reasoning effort (`none`) and a random code that makes it unique. The days don't appear in the list: we added them for the example. Depending on what you write, one or another is used:

| You write | Used | Why |
| --- | --- | --- |
| `3-agent_calculator` | Wednesday's | it's the most recent of the three |
| `3-agent_calculator-openai-gpt-6-luna-none` | Tuesday's | it's the most recent with that model and that effort |
| `3-agent_calculator-openai-gpt-6-luna-none-b0b83a5a` | Monday's | it's the full name, and there is only one like it (if there were more repetitions, they aren't averaged) |

This is also how you compare the same experiment with two different models:

```
uv run python compare_experiments_from_langsmith.py 3-agent_calculator-openai-gpt-6-luna-none 3-agent_calculator-meta-muse-ember-high
```

## Understand the scores

Start with these three:

- **`accuracy`**: the proportion of claims where it got both the decision and the amount right. `0.8` is 80%.
- **`cost_of_mistakes`**: how much money its mistakes would cost. They don't all weigh the same: a wrongful decline counts as $1,500, and passing a case to a person needlessly, $50.
- **`llm_cost`**: what the calls to the model cost, in dollars.

The others help you understand why it fails:

| Score | The question it answers |
| --- | --- |
| `decision_accuracy` | How many decisions does it get right, leaving the amount aside? |
| `precision` | When it approves, is it right to approve? |
| `recall` | Of the claims that should be approved, how many does it approve? |
| `kappa` | Does it do better than chance? 1 is perfect and 0 is the same as chance. |
| `straight_through` | What share of the claims does it decide without using `refer`? |
| `needs_approval` | What share of the claims does a person have to approve before they are paid? |
| `unsupervised_mistakes` | How much money would it pay wrong with nobody checking? |
| `found_fact` | Did it find the fact it needed in its memory? Only appears in experiment 4 with `even-harder`. |

### What a good score looks like

| Score | From… to… | Better | Why |
| --- | --- | --- | --- |
| `accuracy` | 0 to 1 | High | Each claim it gets right is one that nobody has to correct. |
| `decision_accuracy` | 0 to 1 | High | It is never below `accuracy`. If it is far above it, the agent decides well but works out the amounts badly. |
| `precision` | 0 to 1 | High | If it is low, it pays claims it shouldn't. |
| `recall` | 0 to 1 | High | If it is low, customers who should be paid are not. Read it with `precision`: approving everything gives a `recall` of 1. |
| `kappa` | -1 to 1 | High | 1 is perfect, 0 is the same as chance and below 0 is worse than chance. |
| `cost_of_mistakes` | $0 and up | Low | It is money lost. |
| `unsupervised_mistakes` | $0 up to `cost_of_mistakes` | Low | It is paid before anyone can stop it. |
| `needs_approval` | 0 to 1 | Close to the perfect agent | Higher is more work for people; lower can mean that it didn't approve claims it should have. |
| `straight_through` | 0 to 1 | Close to the perfect agent | Lower, it passes on work it could do. Higher, it decides claims it should have passed to a person. |
| `found_fact` | 0 to 1 | High | Without the fact, the agent can only guess. |
| `llm_cost` | $0 and up | Low | Only between agents that are right about as often: a cheap one that makes mistakes ends up expensive. |

`cost_of_mistakes`, `unsupervised_mistakes` and `llm_cost` are sums: only compare runs with the same number of claims.

**The perfect agent** is one that gets everything right. It is the target for the two scores where the ideal is neither the highest nor the lowest value. With the 25 claims it would get:

| Dataset | `needs_approval` | `straight_through` |
| --- | --- | --- |
| `harder` | 0.48 | 0.76 |
| `even-harder` | 0.20 | 0.92 |

There's no need to memorise this: when you compare, it is in the `(perfect agent)` row, and each score is explained below the table.

### Payouts over $1,000 need a person's approval

In a real insurance company, an agent shouldn't pay out a lot of money without anyone looking. So every experiment follows the same rule: if the agent approves more than $1,000, a person has to approve it before it is paid. It isn't the same as `refer`:

| What happens | What is done | Who chooses it |
| --- | --- | --- |
| The agent is sure and it's $1,000 or less | It is paid | The agent |
| The agent is sure, but it's more than $1,000 | A person reviews and approves it | The code, always |
| The agent doesn't know what to do (`refer`) | A person decides | The agent |
| The policy doesn't cover it (`decline`) | It is declined | The agent |

The code applies the rule, not the model, which could forget it. In experiments 1 to 4 nobody is approving anything: they only mark which claims would need it. Number 5 does stop and wait. The agent's answer is still `approve` with its amount, so the other scores don't change.

Two scores come from this, and they are best read together. **`unsupervised_mistakes`** is the part of `cost_of_mistakes` that nobody would see in time: the wrong payments of $1,000 or less. **`needs_approval`** is the work that this safety costs. For example, with these mistakes:

| The agent's mistake | `cost_of_mistakes` | `unsupervised_mistakes` |
| --- | --- | --- |
| It pays $1,836 instead of $1,336 | $500 | $0, the person who approves it sees it |
| It pays $400 on a claim to decline | $400 | $400, nobody sees it |
| It uses `refer` on a clear case | $50 | $0, nothing is paid |

We assume that the person notices the mistake, and in real life that doesn't always happen. The limit is `APPROVAL_LIMIT`, in `shared/payout_calculator.py`.

### How many times to run it

The same model can answer differently each time, so don't trust a single run, or 5 claims. To draw conclusions, use `TINY = False` and `N_TIMES = 3`.

## Read why it made each decision

The scores tell you how much the agent fails, but not why. For that, this command creates a CSV with the handler's decision, the agent's, and the explanation each one gave:

```
uv run python export_rationales_from_langsmith.py 3-agent_calculator
```

The names work the same way as when you compare, and you can also give several to see them side by side. The file is saved in `experiments/` and its name starts with `rationales_`.

## Look at the memory of experiment 4

The agent in experiment 4 can search a memory with the 33 facts in `data/knowledge.json`. It's in Qdrant, a **vector database**. Next to each text it stores a vector: 384 numbers that represent its meaning. That way the agent can search by meaning and not only by exact words.

It is created automatically the first time you run the experiment, in half a minute, inside `4-agent_calculator_rag/qdrant_data`. It runs on your computer and it's free. Don't run this experiment twice at the same time, for example from two terminals, because the database only allows one program to have it open.

An SQL viewer isn't much use for reading it, because the text and the vector are stored together in binary format. That's what `show_memory.py` is for: it doesn't call any paid model and it only reads.

To know whether the memory is right, check two things.

**1. That everything is stored.** This command lists the facts and compares them with the original ones, in `data/knowledge.json`. It has to say `OK` at the end:

```
uv run 4-agent_calculator_rag/show_memory.py
```

**2. That searching brings back the right fact.** Write a search and you'll see the 10 most similar facts, the same ones the agent would get:

```
uv run 4-agent_calculator_rag/show_memory.py "storm near Cancun"
```

```
0.60  National Hurricane Center, August 18, 2026: Tropical Storm Tobias has formed in the western Caribbean...
0.38  National Hurricane Center, June 30, 2026: Tropical Storm Nadia has formed in the southern Gulf of Mexico...
0.36  National Hurricane Center, July 9, 2026: Tropical Storm Marisol has formed east of the Leeward Islands...
```

The number is the similarity: the higher it is, the closer in meaning. Here the right fact comes first, well ahead of the rest. The facts are in English, so search in English.

These two commands go without `python`, unlike the others.

**A correct memory isn't enough: the agent also has to search well.** If it searches for "Halden Arc", the fact about that device comes first. If it searches with a vague description, the fact may not make the top 10. That's what `found_fact` measures. If yours is low, open the claim in LangSmith, see what text the agent used in `qdrant-find`, and try it here.

### How the agent connects to the memory: MCP

MCP (*Model Context Protocol*) is a standard way of giving tools to an agent. A separate program, the **MCP server**, offers the tools, and the agent uses them without knowing how they work inside. It's like a plug: if both sides follow the standard, they fit.

In this repo only experiment 4 uses it. The other tools, `record_decision` and `calculate_payout`, are Python functions written in `shared/tools.py`. We didn't write the memory search: it comes ready-made in Qdrant's official MCP server.

```
agent  →  qdrant-find("Halden Arc")  →  Qdrant MCP server  →  qdrant_data
agent  ←  the 10 most similar facts  ←  Qdrant MCP server  ←  qdrant_data
```

1. **Start the server.** `memory.py` starts it on your computer with `uvx`, which downloads it the first time. There is nothing to install or sign up for.
2. **Get the tools.** `load_mcp_tools` asks the server what it offers and turns it into normal tools for the agent.
3. **Use them.** The agent decides when to call `qdrant-find` and what to search for, just as it decides when to use the calculator.

The server also offers `qdrant-store`, for saving facts. It's only used to fill the memory. During the experiment the server starts in read-only mode, a new one for each claim, so the agent can't change the memory.

## The checkpoints of experiment 5

The agent in experiment 5 works with the same calculator as number 3, but it is written as a LangGraph graph: a series of connected steps. After each step it saves its state (a *checkpoint*) in a Postgres database in [Supabase](https://supabase.com), which has a free plan.

```
agent ⇄ tools → decide → approves over $1,000? ─ yes → approval (waits for a person) → pay
                                               └ no  → pay
```

If it is `refer` or `decline`, it ends after `decide`, with nothing paid. The payments aren't real: each one is just a row in a table.

This brings two things the others don't have. **It really stops** when a person has to approve, and it can wait for hours or days. And **if the program is cut short**, it goes on from the last step saved.

### Set it up

1. Create a project in Supabase, with a password of letters and numbers only. One you already have will do too: everything is saved in a schema of its own, `agent_evals`.
2. Click **Connect**, then **Direct**, and choose **Session pooler**. Copy the address and put your password where it says `[YOUR-PASSWORD]`.
3. Paste it in your `.env`, in `DATABASE_URL`.

The tables are created automatically. A free project pauses after a week without use; if it doesn't connect, check it in Supabase.

### Run it and compare it

```
uv run python 5-graph_agent_human_approval/run_langsmith.py --dataset harder
uv run python compare_experiments_from_langsmith.py 3-agent_calculator 5-graph_agent_human_approval --dataset harder
```

The score is given at `decide`, so a claim counts even if it is left waiting for approval. `harder` is the dataset with the most high payouts: 12 of 25, against 5 in `even-harder`.

**Compare it with number 3, and expect similar scores.** The agent knows the same: saving the steps gives it no new information. If they are similar, that's a good sign: you have added pauses and recovery without making the decisions worse. `speed` includes the time it takes to save to the database.

### See the claims that are waiting, and approve them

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

### Check that it holds up

The scores don't tell you whether the agent stops when it should, or survives a crash. This test does, with made-up answers in place of the model, so it's free:

```
uv run python 5-graph_agent_human_approval/check_durability.py
```

It checks that it only stops over $1,000, that it goes on where it was after the program is killed, that a payment cut short can be finished, and that it never pays twice. Every line has to say `PASS`. It uses your database, and deletes what it saved when it finishes.

### If you take it to production: a table of your own for the runs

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

## Try other models

The models are in the `MODELS` list in `shared/settings.py`, each with its reasoning effort (how much it "thinks" before answering). An experiment run the normal way uses **the first one in the list**. To try another one, add it with the name it has in OpenRouter.

You can also run an experiment with every model in the list, one after another. This is what costs the most, because it repeats the whole experiment for each one:

```
uv run python run_experiment_with_various_models.py 3-agent_calculator
```

When it finishes, get the table that compares them. It only includes runs made with the value of `TINY` you have set at that moment, so that 5-claim tests aren't mixed with 25-claim runs:

```
uv run python compare_experiments_from_langsmith.py --models
```

This table adds three columns: `speed` (seconds per claim), `format_errors` (replies in an unusable format that had to be asked for again) and `failed` (claims left without an answer). It is also saved as a CSV, `models_table_<dataset>.csv`.

<details>
<summary>Run just once with a model that isn't the first one</summary>

Give the model and the effort before the command. They have to be in `MODELS`.

```
# PowerShell (it stays set until you close the terminal)
$env:MODEL="meta/muse-ember"; $env:REASONING_EFFORT="high"; uv run python 1-llm_call/run_langsmith.py

# bash
MODEL=meta/muse-ember REASONING_EFFORT=high uv run python 1-llm_call/run_langsmith.py
```

</details>

## If something goes wrong

- **`429` error**: OpenRouter limits new accounts to 20 requests per minute. The repo already waits between calls to stay under that; if it still happens to you, lower `MAX_REQUESTS_PER_MINUTE` in `shared/settings.py`.
- **The CSV can't be written**: close it in Excel and run the command again.
- **"No experiment starting with..."**: that experiment hasn't been run with that dataset yet, or `--dataset` is missing from the command.

## Where everything is

- **`data/`** holds the claims, the policies and the handler's answers.
- **`experiments/`** holds one folder per experiment and the commands to compare them.
  - Each folder has a short `run_langsmith.py`, with only what makes that experiment different. Folder 4 also has `memory.py`, which prepares the memory, and `show_memory.py`, which shows it. Folder 5 has `graph.py` (the graph), `database.py` (the database), `show_checkpoints.py` and `check_durability.py`.
  - `shared/` holds what they all use:
    - `settings.py`: the settings (models, repetitions, number of claims and default dataset). It's the one you'll change the most.
    - `claims.py`: loads the claims of the chosen dataset.
    - `prompts.py` and `tools.py`: the agents' instructions and tools. `payout_calculator.py` has the calculator's rules and the limit above which a person has to approve.
    - `model.py` and `agent.py`: the call to the model, and running the agent on a claim. `structured_decision.py` asks it for the decision in a fixed format (experiments 1 and 5).
    - `scoring.py` and `reports.py`: the scores and what you see at the end. `score_guide.py` explains each score.
    - `langsmith_run.py`: uploads the claims, runs the experiment and scores it.

## Create your own experiment

Copy the folder of the most similar experiment and change **one single thing**. If you change several at once, you won't know which one caused the difference. The name you give the folder, without spaces, will be the name of the experiment in the commands and in LangSmith.

Make the change inside your folder, not in `shared/`: whatever you change there affects every experiment. If you change something that influences the answers, such as the instructions or a tool, run them again before comparing them.

A good way to work is to start with the simplest thing, add pieces while always keeping the same model, and leave the test with several models for the end.
