# agent-eval-playbook

English | [Español](README_ES.md)

When you build an AI agent, trying it by hand a couple of times doesn't tell you whether it works well, or whether your last change made it better. To know that, you need an evaluation (an *eval*): you give the agent a fixed list of cases whose right answer is already known, and measure how many it gets right.

This repo is a complete example of how to do it. The case is a travel insurance company: the agent reads a claim and decides whether to approve it (`approve`), decline it (`decline`) or pass it to a person (`refer`). If it approves the claim, it also works out how much to pay. We then compare its answer with the one a human claims handler gave.

![Tour of the repo: read the guide, run an experiment, see the charts, open the steps in LangSmith and compare two runs](docs/images/demo.gif)

## The experiments

There are seven versions of the agent. Each one adds a single thing to a simpler one, so you can see what each piece contributes.

| Folder | What it tests |
| --- | --- |
| `1-llm_call` | A single question to the model, with no agent and no tools |
| `2-agent_basic` | An agent with a tool to record its decision |
| `3-agent_calculator` | The previous one, plus a payout calculator |
| `4-agent_calculator_rag` | The previous one, plus a memory where it can look up facts (RAG) |
| `5-graph_agent_human_approval` | Number 3, without the memory, built with LangGraph: it saves every step and stops if a person has to approve |
| `6-graph_parallel_agents` | Number 3, working several claims at once |
| `7-graph_parallel_agents_human_approval` | Number 5, working several claims at once: the ones that need a person wait without stopping the others |

**The folder name is the name of the experiment.** It's the one you use in every command, and also the one that appears in LangSmith.

The first word of the name tells you how it is built:

- **`llm`**: one call to the model.
- **`agent`**: a ready-made agent, with LangChain's `create_agent`. We give it the model, the tools and the instructions, and it organises itself.
- **`graph`**: we define the steps ourselves, with LangGraph, in a `graph.py` file (in 7 there are two: `claim_graph.py` and `dispatcher.py`).

`create_agent` also builds a LangGraph graph inside (the model and the tools, in a loop). The difference is who defines it.

The last four have their own guide, inside their folder: [4: the memory](experiments/4-agent_calculator_rag/README.md), [5: a person's approval](experiments/5-graph_agent_human_approval/README.md), [6: several agents at once](experiments/6-graph_parallel_agents/README.md) and [7: both things together](experiments/7-graph_parallel_agents_human_approval/README.md).

## Main commands

A summary to keep at hand. They are run from the `experiments` folder, and each one is explained in detail further down. If it's your first time, start by [setting up the repo](#set-up-the-repo).

**Paid, because they call the model:**

```
# Run an experiment (change the folder for the one you want)
uv run python 3-agent_calculator/run_langsmith.py

# Run an experiment with every model in the MODELS list
uv run python run_experiment_with_various_models.py 3-agent_calculator
```

**Free, because they only read from LangSmith:**

```
# See which runs you have saved, and their names
uv run python list_runs_from_langsmith.py

# Compare the scores of two or more experiments
uv run python compare_experiments_from_langsmith.py 2-agent_basic 3-agent_calculator

# Compare all the models you have tried
uv run python compare_experiments_from_langsmith.py --models

# Save to a CSV why it made each decision
uv run python export_rationales_from_langsmith.py 3-agent_calculator
```

They all use the claims of `DEFAULT_DATASET`, except `list_runs_from_langsmith.py`, which shows both datasets. To use others, add `--dataset even-harder` at the end.

In more detail: [running](#your-first-evaluation), [choosing the claims](#choose-the-claims), [comparing](#compare-experiments), [reading why it decided](#read-why-it-made-each-decision) and [trying models](#try-other-models). Experiments 4, 5, 6 and 7 also have commands of their own, in the guide inside their folder.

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

A tab also opens in the browser with the **confusion matrix**, which shows what kind of mistakes were made. This is an example with made-up numbers:

![Example of a confusion matrix: the handler's decisions in the rows and the agent's in the columns](docs/images/confusion_matrix.png)

Each row is what the handler decided, and each column what the agent decided. The diagonal, from top left to bottom right, holds the claims where they agree. The others are mistakes: here, for example, the agent approved one claim that the handler had declined (second row, first column).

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

Each experiment gets a letter, so that the tables aren't so wide. The scores come in three tables: whether it decides well, what its mistakes cost, and what it costs and how long it takes. This is a shortened version, with made-up numbers:

```
A = 2-agent_basic-openai-gpt-6-luna-none-5d0c1b7e
B = 3-agent_calculator-openai-gpt-6-luna-none-b0b83a5a

Does it decide well?

         accuracy  decision_accuracy
A            0.60               0.80
B            0.88               0.92
perfect      1.00               1.00

What do its mistakes cost, and how much work does it leave to people?

         cost_of_mistakes
A                  2100.0
B                   350.0
perfect               0.0

What does it cost, and how long does it take?

   llm_cost  seconds_per_claim
A     0.020               3.10
B     0.025               3.80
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

If you want another one, you have to write more of its name. To see all your saved results, of both datasets, run this command:

```
uv run python list_runs_from_langsmith.py
```

It shows when each one was launched, how many claims it ran and its full name. It only reads, so it's free.

Imagine you get these three:

```
Runs with the dataset harder (3)
  LAUNCHED          CLAIMS     NAME
  2026-01-14 10:20  25 claims  3-agent_calculator-meta-muse-ember-high-3fa90c18
  2026-01-13 17:05  25 claims  3-agent_calculator-openai-gpt-6-luna-none-71c2e9d4
  2026-01-12 09:30  25 claims  3-agent_calculator-openai-gpt-6-luna-none-b0b83a5a
```

The name has the experiment, the model (`openai-gpt-6-luna`), its reasoning effort (`none`) and a random code that makes it unique. Those days are a Monday (the 12th), a Tuesday and a Wednesday. Depending on what you write, one or another is used:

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
- **`cost_of_mistakes`**: how much money its mistakes would cost. They don't all weigh the same: a wrongful decline counts as \$1,500, and passing a case to a person needlessly, \$50.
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
| `seconds_per_claim` | How long does one claim take, on average? |
| `slowest_claim` | How long does the slowest claim take? |
| `seconds_per_run` | How long does the whole batch take, also counting the claims that fail? Only in experiments 6 and 7, which work several at once. |
| `replies_429` | How many times did OpenRouter answer "too many requests", on the claims that were answered in the end? |
| `retried_claims` | How many claims failed and had to be tried again, and were answered in the end? Only in experiments 6 and 7. |

### What a good score looks like

| Score | From… to… | Better | Why |
| --- | --- | --- | --- |
| `accuracy` | 0 to 1 | High | Each claim it gets right is one that nobody has to correct. |
| `decision_accuracy` | 0 to 1 | High | It is never below `accuracy`. If it is far above it, the agent decides well but works out the amounts badly. |
| `precision` | 0 to 1 | High | If it is low, it pays claims it shouldn't. |
| `recall` | 0 to 1 | High | If it is low, customers who should be paid are not. Read it with `precision`: approving everything gives a `recall` of 1. |
| `kappa` | -1 to 1 | High | 1 is perfect, 0 is the same as chance and below 0 is worse than chance. |
| `cost_of_mistakes` | \$0 and up | Low | It is money lost. |
| `unsupervised_mistakes` | \$0 up to `cost_of_mistakes` | Low | It is paid before anyone can stop it. |
| `needs_approval` | 0 to 1 | Close to the perfect agent | Higher is more work for people; lower can mean that it didn't approve claims it should have. |
| `straight_through` | 0 to 1 | Close to the perfect agent | Lower, it passes on work it could do. Higher, it decides claims it should have passed to a person. |
| `found_fact` | 0 to 1 | High | Without the fact, the agent can only guess. |
| `llm_cost` | \$0 and up | Low | Only between agents that are right about as often: a cheap one that makes mistakes ends up expensive. [Careful with the cache](#careful-with-the-cost-the-second-run-can-be-cheaper). |
| `seconds_per_claim` | 0 and up | Low | The customer waits less. Working several claims at once doesn't lower it. |
| `slowest_claim` | 0 and up | Low | A batch can never take less than this. |
| `seconds_per_run` | `slowest_claim` and up | Low | It's what goes down when several claims are worked at once. |
| `replies_429` | 0 and up | Low | Each one is a call that had to be made again. Many mean too many agents at once. |
| `retried_claims` | 0 and up | Low | The calls of the failed attempt are paid for, and `llm_cost` doesn't include them. |

If you turn on the limit of requests per minute (`MAX_REQUESTS_PER_MINUTE`), the times don't include that wait, except `seconds_per_run`.

`cost_of_mistakes`, `unsupervised_mistakes`, `llm_cost`, `seconds_per_run`, `replies_429` and `retried_claims` are for the whole run: only compare runs with the same number of claims.

No score counts the claims that failed for good, except `seconds_per_run`. That's why a 0 in `replies_429` or `retried_claims` doesn't mean that all went well: also check whether the terminal warns of failed claims.

**The perfect agent** is one that gets everything right. It is the target for the two scores where the ideal is neither the highest nor the lowest value. With the 25 claims it would get:

| Dataset | `needs_approval` | `straight_through` |
| --- | --- | --- |
| `harder` | 0.48 | 0.76 |
| `even-harder` | 0.20 | 0.92 |

There's no need to memorise this: when you compare, it is in the `perfect` row, and each score is explained below the tables.

### Careful with the cost: the second run can be cheaper

**If you launch two experiments in a row, the second one can cost quite a lot less without being any better.** This is due to *prompt caching*.

**What prompt caching is.** The *prompt* is all the text we send to the model in each call. Here it has the instructions, the policy wording and the claim. The instructions and the policy wording are the same in every call; only the claim changes, and it goes at the end:

```
Call 1:  [ instructions + policy wording ]  [ claim 1 ]
Call 2:  [ instructions + policy wording ]  [ claim 2 ]
           ↑ the same as before                ↑ new
```

The model has to process all that text before it answers, and that is paid for. To avoid repeating work, the provider keeps the first part, already processed, for a while: that is the **cache**. If the next call starts with the same text, it reuses it and **charges much less for that part**. It's like a teacher who has already read the book: for the second question, they only have to read the question.

**Only the text we send is kept, not the answers.** The model thinks each claim through again, so the cache changes the price but doesn't copy the decisions. In this repo there is nothing to turn on: the provider does it by itself.

**Why it misleads you when you compare.** The first run fills the cache, and the second one finds it full. It happened to us with experiment 6: the same agent, the same model and the same 25 claims, launched five minutes apart:

| | First | Second |
| --- | --- | --- |
| Calls to the model | 64 | 64 |
| Part of the text sent that was already in the cache | 81% | 95% |
| `llm_cost` | 0.0119 | 0.0078 |

The second one cost 34% less for the same work. The first one used the cache too, because its 64 calls share the beginning, but it had to fill it.

**What to do so that it doesn't mislead you:**

- **Don't choose an agent for a small difference in cost.** It may come only from the order you launched them in.
- **To compare them fairly,** launch each one twice in a row and compare the second runs. Or leave a good while between them, so that the cache is cleared: with this model it lasts about 30 minutes, but it depends on the provider.
- **To see it in LangSmith,** open a call to the model and look at how many of its input tokens (the pieces text is measured in) are `cache_read`: those are the ones that came from the cache.

### Payouts over \$1,000 need a person's approval

In a real insurance company, an agent shouldn't pay out a lot of money without anyone looking. So every experiment follows the same rule: if the agent approves more than \$1,000, a person has to approve it before it is paid. It isn't the same as `refer`:

| What happens | What is done | Who chooses it |
| --- | --- | --- |
| The agent is sure and it's \$1,000 or less | It is paid | The agent |
| The agent is sure, but it's more than \$1,000 | A person reviews and approves it | The code, always |
| The agent doesn't know what to do (`refer`) | A person decides | The agent |
| The policy doesn't cover it (`decline`) | It is declined | The agent |

The code applies the rule, not the model, which could forget it. Only experiments 5 and 7 really stop and wait for someone. In the others nobody is approving anything: they only mark which claims would need it. The agent's answer is still `approve` with its amount, so the other scores don't change.

Two scores come from this, and they are best read together. **`unsupervised_mistakes`** is the part of `cost_of_mistakes` that nobody would see in time: the wrong payments of \$1,000 or less. **`needs_approval`** is the work that this safety costs. For example, with these mistakes:

| The agent's mistake | `cost_of_mistakes` | `unsupervised_mistakes` |
| --- | --- | --- |
| It pays \$1,836 instead of \$1,336 | \$500 | \$0, the person who approves it sees it |
| It pays \$400 on a claim to decline | \$400 | \$400, nobody sees it |
| It uses `refer` on a clear case | \$50 | \$0, nothing is paid |

We assume that the person notices the mistake, and in real life that doesn't always happen. The limit is `APPROVAL_LIMIT`, in `shared/payout_calculator.py`.

### Add a score by hand: `create_feedback`

The scores in the tables above are given automatically. When you run an experiment, the program compares each of the agent's answers with the handler's and saves the result in LangSmith. You don't have to do anything.

But there are things that no program can know at that moment, because they depend on a person or happen later. For example:

- **Whether the customer was happy:** the 👍 or 👎 they give to an answer.
- **Whether the person who reviews a payment agrees with the agent:** they approve it or reject it.
- **Whether the decision turned out to be a bad one:** weeks later, a customer appeals and they were right.

That's what `create_feedback` is for: it adds a score to one of the agent's answers that is already saved in LangSmith. It's like going back to an exam that has been marked and writing something in the margin.

**In this repo, experiment 7 uses it.** When Dana rejects a payment because the receipt is missing, it's saved like this:

```python
from langsmith import Client

Client().create_feedback(
    run_id,                                  # which of the agent's answers gets the score
    key="person_approved",                   # the name of the score
    score=0,                                 # 1 = approved, 0 = rejected
    comment="Dana: the receipt is missing",  # the reason
    session_id=project_id,                   # the LangSmith experiment where that answer is
)
```

Afterwards, in LangSmith, you'll see `person_approved` next to the claim's other scores. `run_id` and `project_id` are the ids that LangSmith gives to each answer and each experiment. Experiment 7 saves them in its database, so you don't have to look for them.

### How many times to run it

The same model can answer differently each time, so don't trust a single run, or 5 claims. To draw conclusions, use `TINY = False` and `N_TIMES = 3`.

## Read why it made each decision

The scores tell you how much the agent fails, but not why. For that, this command creates a CSV with the handler's decision, the agent's, and the explanation each one gave:

```
uv run python export_rationales_from_langsmith.py 3-agent_calculator
```

The names work the same way as when you compare, and you can also give several to see them side by side. The file is saved in `experiments/` and its name starts with `rationales_`.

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

This table adds three columns: `at_once` (how many claims were worked at the same time: 1, except in experiments 6 and 7), `format_errors` (replies in an unusable format that had to be asked for again) and `failed` (claims left without an answer). It is also saved as a CSV, `models_table_<dataset>.csv`.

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

- **`429` error**: OpenRouter is getting too many requests from you. It can happen with a new account. Set `MAX_REQUESTS_PER_MINUTE = 18` in `shared/settings.py`: the repo will wait between calls so as not to go over that number. If it still happens to you, lower it. In experiments 6 and 7, first try lowering `MAX_CONCURRENCY`.
- **The CSV can't be written**: close it in Excel and run the command again.
- **"No experiment starting with..."**: that experiment hasn't been run with that dataset yet, or `--dataset` is missing from the command.

## Where everything is

- **`data/`** holds the claims, the policies and the handler's answers.
- **`experiments/`** holds one folder per experiment and the commands to compare them.
  - Each folder has a short `run_langsmith.py`, with only what makes that experiment different. Folder 4 also has `memory.py`, which prepares the memory, and `show_memory.py`, which shows it. Folder 5 has `graph.py` (the graph), `database.py` (the database), `show_checkpoints.py` and `check_durability.py`. Folder 6 has its own `graph.py`, and `check_parallel.py`, which tests it for free. Folder 7 has `claim_graph.py` (the graph of one claim), `dispatcher.py` (the one that hands them out), `database.py`, `review_claims.py` (to approve or reject), `langsmith_notes.py` (which notes those decisions in LangSmith) and `check_batch.py`, which tests it without calling the model.
  - `shared/` holds what they all use:
    - `settings.py`: the settings (models, repetitions, number of claims and default dataset). It's the one you'll change the most.
    - `claims.py`: loads the claims of the chosen dataset.
    - `prompts.py` and `tools.py`: the agents' instructions and tools. `payout_calculator.py` has the calculator's rules and the limit above which a person has to approve.
    - `model.py` and `agent.py`: the call to the model, and running the agent on a claim. `structured_decision.py` asks it for the decision in a fixed format (experiments 1, 5 and 7).
    - `scoring.py` and `reports.py`: the scores and what you see at the end. `score_guide.py` explains each score.
    - `colors.py`: the colours of the terminal. If you don't want them, set `NO_COLOR=1`.
    - `langsmith_run.py`: uploads the claims, runs the experiment and scores it.

## Create your own experiment

Copy the folder of the most similar experiment and change **one single thing**. If you change several at once, you won't know which one caused the difference. The name you give the folder, without spaces, will be the name of the experiment in the commands and in LangSmith.

Make the change inside your folder, not in `shared/`: whatever you change there affects every experiment. If you change something that influences the answers, such as the instructions or a tool, run them again before comparing them.

A good way to work is to start with the simplest thing, add pieces while always keeping the same model, and leave the test with several models for the end.

## Where this repo comes from

I built this repo while taking the course [The complete roadmap to FDE and AI Architect with Agent Harness Engineering, LangGraph, ADLC, MCP, AWS AgentCore, Evals](https://www.udemy.com/course/ai-fde-forward-deployed-engineer-agentic-ai-architect/), by Ed Donner. The original idea and the exercises it starts from are his.

**The data is his too.** The claims, the policies, the handler's decisions, the plans, the policy wording and the facts in the memory come from the course. I only made small changes, such as taking out the name of the insurance company. They are made up: there are no real customers.

**What I have done on my own:**

- **From notebooks to Python files.** The course uses Jupyter notebooks a lot, which are great for learning step by step. I prefer to move the exercises to `.py` files, to get used to what I would find in production: code split into modules, run from the terminal and easy to review in Git.
- **My own choice of experiments.** I haven't copied the whole course. I chose the experiments that interested me, changed them to my liking and added variants.
- **A playbook to reuse.** The experiments share the code that loads the claims, calls the model, scores and compares. That way you can change the model, the claims or the number of repetitions without touching the experiments, run one with several models in a single command and see the results together in a table.
