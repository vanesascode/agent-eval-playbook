# Shows the scores of several LangSmith experiments in a table, one per row.
# It is the same as the table in the notebook (pd.DataFrame([average_scores(...), ...]).round(3)),
# but it reads the results from LangSmith, because each experiment runs in a different script.
#
# It is in the experiments/ folder (outside each experiment) because it works for any experiment, present or future, in any folder.
# Only experiments run with the same dataset are compared. --dataset chooses which one (harder or even-harder);
# without it, DEFAULT_DATASET in shared/settings.py. It works with --models too.
#
# Usage (from experiments/):  uv run python compare_experiments_from_langsmith.py 2-agent_basic 3-agent_calculator
# Each argument is the folder of an experiment, alone or with the model and the effort (it takes the most recent launch
# and averages its N_TIMES repetitions),
# or the full name, as in export_rationales_from_langsmith.py.
#
# Usage with --models:     uv run python compare_experiments_from_langsmith.py --models
# One row for each combination of experiment, model, reasoning and claims at once. It prints two tables in the terminal (accuracy, cost_of_mistakes
# and seconds_per_claim with one column for each repetition and one for the average; then decision_acc and recall the same way, and the other scores) and
# saves models_table_<dataset>.csv, in this folder, with all the columns as numbers.
# at_once is how many claims were worked at the same time: 1, except in experiments 6 and 7 (MAX_CONCURRENCY). 5 at once and 25 at once are different rows.
# technique is LLM (a single call to the model) or Agent (a model with tools in a loop); experiment is the folder of the experiment.
# It reads the metadata that each experiment saves when it is launched (model, reasoning, technique, tiny, batch), takes the latest
# launch of each combination and averages its N_TIMES repetitions. There is no need to give any names.

import asyncio
from pathlib import Path

import pandas as pd

from export_rationales_from_langsmith import (
    DATASET,
    SEARCH_DAYS,
    client,
    experiment_answers,
    fetch_runs,
    find_repetitions,
    folder_of,
    names_from_command_line,
)
from shared import colors
from shared.claims import DATASET_KEY, claims, expected_output, is_tiny
from shared.score_guide import MODELS_GUIDE, SCORE_GUIDE, guide_text
from shared.scoring import perfect_scores, run_scores, score_table
from shared.settings import MODELS, TINY

# Scores of --models that not every experiment has. seconds_per_claim is not here: it has its own columns, one for each repetition.
TIME_AND_RETRIES = ["slowest_claim", "seconds_per_run", "replies_429", "retried_claims"]


def answers_line(run_name, claims_run, errors):
    """How many claims one run answered and, if some failed, how many and the first reason."""
    if not claims_run:
        return f"  {run_name}: no claims at all (it was interrupted, or it is more than {SEARCH_DAYS} days old)"
    line = f"  {run_name}: {claims_run - len(errors)} answered, {len(errors)} failed"
    if errors:
        line += f". First error: {' '.join(errors[0].split())[:150]}"
    return line


# The comparison is printed in three tables, one for each question, because with all the scores in one it does not fit in the terminal.
QUESTIONS = {
    "Does it decide well?": ["accuracy", "decision_accuracy", "precision", "recall", "kappa", "found_fact"],
    "What do its mistakes cost, and how much work does it leave to people?": ["cost_of_mistakes", "unsupervised_mistakes", "needs_approval", "straight_through"],
    "What does it cost, and how long does it take?": ["llm_cost", "seconds_per_claim", "slowest_claim", "seconds_per_run", "replies_429", "retried_claims"],
}


def painted(table):
    """The table as text, with the letter of each experiment in its colour and the target (perfect) in grey."""
    header, *rows = table.to_string(na_rep="-").split("\n")
    return "\n".join([header] + [colors.style(row, "grey") if row.startswith("perfect") else colors.letter(row[0]) + row[1:] for row in rows])


def compare(names):
    """One row of scores per experiment, averaged over its repetitions and computed only over the claims that all of them answered."""
    examples = list(client.list_examples(dataset_name=DATASET))
    examples_by_id = {example.id: example for example in examples}
    expected_by_claim = {example.metadata["claim_id"]: example.outputs for example in examples}

    # Each experiment gets a letter: the full names are too long for the tables.
    experiments = {chr(ord("A") + position): find_repetitions(name) for position, name in enumerate(names)}
    for letter, repetitions in experiments.items():
        average = f" (average of {len(repetitions)} repetitions)" if len(repetitions) > 1 else ""
        print(f"{colors.letter(letter)} = {', '.join(repetition.name for repetition in repetitions)}{average}")
    runs_by_project = asyncio.run(fetch_runs([str(repetition.id) for repetitions in experiments.values() for repetition in repetitions]))

    # A claim that failed in an experiment (for example, because of a token limit) has no answer from the agent.
    answers, answered, some_failed = {}, [], False
    for name, repetitions in experiments.items():
        answers[name] = []
        for repetition in repetitions:
            by_claim = experiment_answers(runs_by_project[str(repetition.id)], examples_by_id)
            errors = [answer["error"] for answer in by_claim.values() if "error" in answer]
            answers[name].append({claim_id: answer for claim_id, answer in by_claim.items() if "error" not in answer})
            answered.append(answers_line(repetition.name, len(by_claim), errors))
            some_failed = some_failed or bool(errors)

    # To make the comparison fair, all the experiments are scored on the same claims.
    shared_claims = set.intersection(*(set(by_claim) for repetitions in answers.values() for by_claim in repetitions))
    if not shared_claims:
        raise SystemExit(
            "\nThere is nothing to compare: no claim was answered by every experiment in every repetition.\n"
            + "\n".join(answered)
            + "\n\nWhat you can do: run again the experiment with missing answers, or write the full name of another run that has them."
            "\nTo see the names of all the runs: uv run python list_runs_from_langsmith.py"
        )
    if some_failed:
        print("\nSome claims failed, and a claim that failed anywhere is left out of the comparison:\n" + "\n".join(answered))
    print(f"Scoring {len(shared_claims)} of the {len(expected_by_claim)} claims (the ones every experiment answered)\n")

    scores = {}
    for name, repetitions in answers.items():
        scores[name] = pd.DataFrame([
            run_scores(score_table([(claim_id, by_claim[claim_id], expected_by_claim[claim_id]) for claim_id in sorted(shared_claims)]))
            for by_claim in repetitions
        ]).mean()
    # The last row is the target: what an agent with all the right answers would get on these same claims.
    scores["perfect"] = perfect_scores([(claim_id, expected_by_claim[claim_id]) for claim_id in sorted(shared_claims)])
    table = pd.DataFrame(scores).T.round(3)
    table = table[[name for name in SCORE_GUIDE if name in table.columns]]  # the same order as the guide
    if table.drop("perfect").get("found_fact", pd.Series(dtype=float)).isna().all():
        table = table.drop(columns="found_fact", errors="ignore")  # none of these experiments has a memory
    return table


def launch_numbers(projects, runs_by_project, examples_by_id, expected_by_claim):
    """The numbers of each repetition (one experiment each) of one launch: counts, mistakes, seconds a claim, and the averaged metrics."""
    repetitions, failed = [], 0
    for project in sorted(projects, key=lambda project: project.start_time):
        runs = runs_by_project[str(project.id)]
        answers = experiment_answers(runs, examples_by_id)
        failed += sum("error" in answer for answer in answers.values())
        pairs = [(claim_id, answer, expected_by_claim[claim_id]) for claim_id, answer in answers.items() if "error" not in answer]
        if not pairs:
            # Every call of this experiment failed: there is nothing to score.
            continue
        table = score_table(pairs)
        # The seconds each claim took, without the wait for the request limit (decide saves them). Earlier experiments
        # did not save them: how long the run lasted in LangSmith is used instead.
        seconds = [answer["seconds"] for answer in answers.values() if "seconds" in answer]
        # A batch of experiment 7 that was cut short has no times either, and there how long it lasted in LangSmith means nothing.
        if not seconds and not any(answer.get("continued") for answer in answers.values()):
            seconds = [(run.end_time - run.start_time).total_seconds() for run in runs if run.start_time and run.end_time]
        approvals = table["handler"] == "approve"
        repetitions.append({
            "claims": len(table),  # claims that answered: fewer than the dataset's when some failed
            "right": int(table["right"].sum()),
            "decisions_right": int((table["agent"] == table["handler"]).sum()),
            "handler_approvals": int(approvals.sum()),
            "approvals_found": int((approvals & (table["agent"] == "approve")).sum()),
            "mistakes": float(table["mistake_cost"].sum()),
            "seconds_per_claim": sum(seconds) / len(seconds) if seconds else None,
            "format_errors": sum(answer.get("format_errors", 0) for answer in answers.values() if "error" not in answer),  # unusable replies that had to be asked for again
            "scores": run_scores(table),
        })
    return repetitions, failed


def models_tables():
    """The comparison of models. Returns (table 1, table 2, table for the CSV): one row per experiment + model + reasoning + claims at once, from its latest launch.

    Table 1: accuracy, cost_of_mistakes and seconds_per_claim, one column for each repetition (N_TIMES) and one for the average.
    Table 2: decision accuracy and recall, the same way, then the metrics that are only an average.
    The CSV has all the columns, as numbers: Excel would take "8/14" for a date.
    """
    examples = list(client.list_examples(dataset_name=DATASET))
    examples_by_id = {example.id: example for example in examples}
    expected_by_claim = {example.metadata["claim_id"]: example.outputs for example in examples}

    # Each experiment saves its metadata (what was given in client.evaluate(metadata=...)) in project.extra["metadata"].
    # The experiments of one launch (N_TIMES) share the value of "batch".
    launches = {}
    for project in client.list_projects(reference_dataset_name=DATASET):
        meta = (project.extra or {}).get("metadata", {})
        if "technique" not in meta:
            continue  # experiments from before this table, with no metadata
        if meta.get("tiny") != TINY:
            continue  # a 5-claim test is not compared with a 25-claim launch: only those with the current TINY
        # kind: LLM (one call to the model) or Agent (a model with tools in a loop). Earlier experiments did not save it: it is worked out from the technique.
        kind = meta.get("kind") or ("Agent" if meta["technique"].startswith("Agent") else "LLM")
        key = (kind, folder_of(project.name, meta["model"], meta["reasoning"]), meta["model"], meta["reasoning"], int(meta.get("max_concurrency", 1)))
        launches.setdefault(key, {}).setdefault(meta["batch"], []).append(project)
    if not launches:
        raise SystemExit(f"No experiments launched with TINY = {TINY} yet: run one of the run_langsmith.py scripts first, or change TINY in shared/settings.py")
    latest = {key: batches[max(batches)] for key, batches in launches.items()}

    project_ids = [str(project.id) for projects in latest.values() for project in projects]
    runs_by_project = asyncio.run(fetch_runs(project_ids))

    # The rows are in the order of MODELS (none, low, medium, high), not in alphabetical order. A model that is no longer in the list goes last.
    order = {(entry["model"], entry["effort"]): position for position, entry in enumerate(MODELS)}
    def row_order(key):
        kind, experiment, model, reasoning, at_once = key
        return (experiment, kind, order.get((model, reasoning), len(MODELS)), model, reasoning, at_once)

    results = {
        key: launch_numbers(latest[key], runs_by_project, examples_by_id, expected_by_claim)
        for key in sorted(latest, key=row_order)
    }
    n_runs = max(len(repetitions) for repetitions, _ in results.values())  # N_TIMES; a launch with fewer gets "-"

    def per_run(rows, name, values, fmt, avg_fmt):
        """Adds the columns name_run1 ... name_runN and name_avg to a row."""
        for i in range(n_runs):
            rows[f"{name}_run{i + 1}"] = fmt(values[i]) if i < len(values) and values[i] is not None else "-"
        known = [value for value in values if value is not None]
        rows[f"{name}_avg"] = avg_fmt(sum(known) / len(known)) if known else "-"

    first, second, csv = [], [], []
    for (kind, experiment, model, reasoning, at_once), (repetitions, failed) in results.items():
        if not repetitions:
            # No repetition has answers to score (for example, the model does not accept that effort): there is no row to show.
            print(f"(left out: {model} / {reasoning} has no answers to score, {failed} claims failed)")
            continue
        ident = {"LLM": model, "reasoning": reasoning, "at_once": at_once}
        column = lambda name: [repetition[name] for repetition in repetitions]  # noqa: E731
        claims = column("claims")
        right_counts = [f"{r}/{c}" for r, c in zip(column("right"), claims)]
        decision_counts = [f"{r}/{c}" for r, c in zip(column("decisions_right"), claims)]
        recall_counts = [f"{r}/{c}" for r, c in zip(column("approvals_found"), column("handler_approvals"))]
        avg_claims = sum(claims) / len(claims)
        avg_approvals = sum(column("handler_approvals")) / len(repetitions)
        mean = pd.DataFrame([repetition["scores"] for repetition in repetitions]).mean()

        row1 = {**ident, "technique": kind, "experiment": experiment}
        for i in range(n_runs):
            row1[f"accuracy_run{i + 1}"] = right_counts[i] if i < len(repetitions) else "-"
        row1["accuracy_avg"] = f"{sum(column('right')) / len(repetitions):.1f}/{avg_claims:.0f}"
        per_run(row1, "mistakes", column("mistakes"), lambda v: f"${v:,.0f}", lambda v: f"${v:,.0f}")
        per_run(row1, "seconds_per_claim", column("seconds_per_claim"), lambda v: f"{v:.1f}s", lambda v: f"{v:.1f}s")
        first.append(row1)

        row2 = dict(ident)
        for i in range(n_runs):
            row2[f"decision_acc_run{i + 1}"] = decision_counts[i] if i < len(repetitions) else "-"
        row2["decision_acc_avg"] = f"{sum(column('decisions_right')) / len(repetitions):.1f}/{avg_claims:.0f}"
        for i in range(n_runs):
            row2[f"recall_run{i + 1}"] = recall_counts[i] if i < len(repetitions) else "-"
        row2["recall_avg"] = f"{sum(column('approvals_found')) / len(repetitions):.1f}/{avg_approvals:.0f}"
        row2.update({
            "precision": round(mean["precision"], 3),
            "kappa": round(mean["kappa"], 3),
            "unsupervised_mistakes": round(mean["unsupervised_mistakes"], 2),
            "needs_approval": round(mean["needs_approval"], 3),
            "straight_through": round(mean["straight_through"], 3),
            "found_fact": round(mean["found_fact"], 3) if "found_fact" in mean else "-",
            "llm_cost": round(mean["llm_cost"], 4),
            **{name: round(mean[name], 1) if name in mean else "-" for name in TIME_AND_RETRIES},
            "format_errors": sum(column("format_errors")),
            "failed": failed,
        })
        second.append(row2)

        # CSV: the same columns, as numbers. claims and handler_approvals are the denominators of the counts.
        row3 = {**ident, "technique": kind, "experiment": experiment, "claims": round(avg_claims, 1), "handler_approvals": round(avg_approvals, 1)}
        for name, key, ndigits in [("accuracy", "right", 1), ("mistakes", "mistakes", 0), ("seconds_per_claim", "seconds_per_claim", 1), ("decision_acc", "decisions_right", 1), ("recall", "approvals_found", 1)]:
            values = column(key)
            for i in range(n_runs):
                row3[f"{name}_run{i + 1}"] = round(values[i], ndigits) if i < len(values) and values[i] is not None else None
            known = [value for value in values if value is not None]
            row3[f"{name}_avg"] = round(sum(known) / len(known), ndigits) if known else None
        row3.update({
            "precision": round(mean["precision"], 3),
            "kappa": round(mean["kappa"], 3),
            "unsupervised_mistakes": round(mean["unsupervised_mistakes"], 2),
            "needs_approval": round(mean["needs_approval"], 3),
            "straight_through": round(mean["straight_through"], 3),
            "found_fact": round(mean["found_fact"], 3) if "found_fact" in mean else None,
            "llm_cost": round(mean["llm_cost"], 4),
            **{name: round(mean[name], 1) if name in mean else None for name in TIME_AND_RETRIES},
            "format_errors": sum(column("format_errors")),
            "runs": len(repetitions),
            "failed": failed,
        })
        csv.append(row3)
    return pd.DataFrame(first), pd.DataFrame(second), pd.DataFrame(csv)


if __name__ == "__main__":
    names = names_from_command_line()  # --dataset is not here: shared/claims.py has already taken it out
    print(f"Dataset: {DATASET}")
    if names == ["--models"]:
        first, second, csv = models_tables()
        print(f"Only launches with TINY = {TINY}, the value in shared/settings.py.")
        print("Latest launch of each combination, one column for each repetition and one for the average (avg). llm_cost is what the whole queue costs once.\n")
        print(first.to_string())
        print("\nat_once: how many claims were worked at the same time.")
        print("decision_acc: decisions right (out of the claims). recall: the handler's approvals the model also approved (out of the handler's approvals).")
        print("mistakes is cost_of_mistakes, and decision_acc is decision_accuracy. A - means that the score does not apply.\n")
        print(second.to_string())
        perfect = perfect_scores([(claim["claim_id"], expected_output(claim)) for claim in claims if is_tiny(claim) or not TINY])
        print(f"\nAn agent with all the right answers would get: needs_approval {perfect['needs_approval']:.2f}, straight_through {perfect['straight_through']:.2f}.")
        print(f"\n{guide_text(SCORE_GUIDE | MODELS_GUIDE)}")
        output = Path(__file__).parent / f"models_table_{DATASET_KEY}.csv"
        try:
            csv.to_csv(output, index=False, encoding="utf-8-sig")  # utf-8-sig: Excel opens it with the right accents
        except PermissionError:
            raise SystemExit(f"Could not write {output}: close it in Excel and run the command again")
        print(f"\nAll the columns, as numbers, saved in {output}")
        raise SystemExit
    if len(names) < 2:
        raise SystemExit('Pass at least two experiment names, for example: 2-agent_basic 3-agent_calculator, or --models')
    table = compare(names)
    for question, scores in QUESTIONS.items():
        part = table[[score for score in scores if score in table.columns]].dropna(how="all")  # the perfect agent has no cost and no times
        print(f"{colors.style(question, 'title')}\n\n{painted(part)}\n")
    print(f"{colors.style('perfect', 'grey')} is what an agent with all the right answers would get on these claims: the target to get close to.")
    print("\n" + guide_text({name: score for name, score in SCORE_GUIDE.items() if name in table.columns}))
