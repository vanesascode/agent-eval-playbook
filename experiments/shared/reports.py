"""What is shown on the screen: the confusion matrix, the timeline of a batch and the report at the end of an experiment."""

import os
import re

import pandas as pd
import plotly.express as px

from shared.claims import labels
from shared.colors import COLORS_ON, right_or_wrong, style
from shared.payout_calculator import APPROVAL_LIMIT
from shared.score_guide import SCORE_GUIDE
from shared.scoring import DECISIONS, average_scores, is_right, needs_approval, perfect_scores


def show_answer(claim_id, answer):
    """Print the agent's answer to one claim, whether it is right, and whether a person would have to approve it."""
    note = style(" (needs a person's approval)", "warning") if needs_approval(answer) else ""
    expected = labels[claim_id]
    right = is_right(answer, expected)
    handler = "" if right else style(f"   the handler: {expected['decision']} ${expected['payout']:,.2f}", "grey")
    print(f"{right_or_wrong(right)} {claim_id}: {answer['decision']} ${answer['payout']:,.2f}{note}{handler}")


def show_confusion_matrix(table, title):
    """Draw the confusion matrix, with the handler's decision on each row and the agent's in each column."""
    if os.getenv("NO_PLOTS"):  # run_experiment_with_various_models.py sets it, so that it does not open a browser tab for each run
        return
    matrix = pd.crosstab(table["handler"], table["agent"]).reindex(index=DECISIONS, columns=DECISIONS, fill_value=0)
    fig = px.imshow(matrix, text_auto=True, color_continuous_scale="Blues", labels={"x": "Agent", "y": "Handler", "color": "Claims"}, title=title)
    fig.show()


# How each attempt ended -> its colour. The words are in the legend and the seconds on each bar, so it can be read without the colours.
ATTEMPT_COLORS = {"answered": "#0aac23", "failed, tried again": "#fbb315", "failed for good": "#dc3c3d"}


def timeline_rows(answers):
    """One row for each attempt at a claim, from the answers of a batch: {claim_id: answer}."""
    rows = []
    for claim_id, answer in answers.items():
        for number, attempt in enumerate(answer["attempts"], start=1):
            is_last = number == len(answer["attempts"])
            started, finished = pd.Timestamp(attempt["started"]), pd.Timestamp(attempt["finished"])
            rows.append({
                "claim_id": claim_id,
                "attempt": number,
                "started": started,
                "finished": finished,
                "seconds": round((finished - started).total_seconds(), 1),
                "outcome": "answered" if not attempt["error"] else "failed for good" if is_last else "failed, tried again",
                "replies_429": attempt["replies_429"],
                "error": attempt["error"][:150],
            })
    return pd.DataFrame(rows)


def most_at_once(rows):
    """The most attempts that were running at the same moment."""
    # +1 when one starts and -1 when it finishes, in order of time. If two are at the same instant, the end goes first.
    moments = sorted([(time, 1) for time in rows["started"]] + [(time, -1) for time in rows["finished"]])
    running = most = 0
    for _, change in moments:
        running += change
        most = max(most, running)
    return most


def show_timeline(answers, title):
    """Draw each claim as a bar, from when it started to when it finished. A claim that was tried again has one bar for each attempt."""
    if os.getenv("NO_PLOTS"):
        return
    rows = timeline_rows(answers)
    total = (rows["finished"].max() - rows["started"].min()).total_seconds()
    fig = px.timeline(
        rows,
        x_start="started",
        x_end="finished",
        y="claim_id",
        color="outcome",
        color_discrete_map=ATTEMPT_COLORS,
        text=rows["seconds"].map("{:.1f} s".format),
        hover_data=["attempt", "seconds", "replies_429", "error"],
        title=f"{title}<br><sup>{len(answers)} claims in {total:.0f} seconds, {most_at_once(rows)} at once at most. Each bar is a claim: where it starts, where it ends and how long it took</sup>",
        labels={"claim_id": "", "outcome": "", "started": "Started", "finished": "Finished", "seconds": "Seconds", "attempt": "Attempt", "replies_429": "429 replies", "error": "Error"},
        template="plotly_white",
        height=max(400, 160 + 26 * len(answers)),
    )
    fig.update_yaxes(categoryorder="array", categoryarray=list(answers)[::-1])  # the first claim at the top
    fig.update_xaxes(title="Time of day", tickformat="%H:%M:%S")
    fig.update_traces(textposition="outside", cliponaxis=False, textfont_color="#0b0b0b")
    fig.update_layout(bargap=0.3, legend={"orientation": "h", "y": 1.0, "yanchor": "bottom", "x": 1, "xanchor": "right"}, showlegend=True)
    fig.show()


def approval_summary(waiting, mistakes, unsupervised):
    """The two approval scores, in words."""
    unchecked = style(f"${unsupervised:,.2f}", "bad" if unsupervised else "good")
    return (
        f"\nApprovals of more than ${APPROVAL_LIMIT:,.0f} need a person's approval: {waiting:.0%} of the claims."
        f"\nOf the ${mistakes:,.2f} that the mistakes cost, {unchecked} would be paid wrong with nobody checking."
    )


def paint_scores(text, averages, perfect):
    """Colour the averages in the table of scores: green if they are as good as the perfect agent's, yellow if not."""
    header, *rows = text.split("\n")
    painted = [style(header, "grey")]
    for row, average, target in zip(rows, averages, perfect):
        if pd.notna(target):
            row = re.sub(r"^(\S+\s+)(\S+)", lambda found: found[1] + style(found[2], "good" if average == target else "warning"), row)
        painted.append(row)
    return "\n".join(painted)


def show_report(table, title):
    """Draw and print the results of one experiment."""
    show_confusion_matrix(table, title)

    # The rationale column is left out: each one is a whole paragraph and it makes the table too wide for the terminal.
    # The rationales are in LangSmith, and export_rationales_from_langsmith.py puts them in a CSV.
    wrong = table[~table["right"]].assign(payout_diff=lambda t: t["agent_payout"] - t["handler_payout"])
    columns = ["claim_id", "run", "handler", "agent", "handler_payout", "agent_payout", "payout_diff", "mistake_cost", "needs_approval"]
    if table["found_fact"].notna().any():  # only an agent with memory, on claims that need a fact
        columns.append("found_fact")
    if wrong.empty:
        print(f"\n{right_or_wrong(True)} {style(f'{title} got all the {len(table)} answers right', 'good')}")
    else:
        print(f"\n{right_or_wrong(False)} {style(f'{len(wrong)} of {len(table)} answers wrong (the decision or the amount): {title}', 'bad')}\n")
        header, *rows = wrong.sort_values(["claim_id", "run"])[columns].to_string(index=False, float_format=lambda value: f"{value:,.2f}").split("\n")
        print("\n".join([style(header, "grey"), *(re.sub(r"\S+", lambda claim_id: style(claim_id[0], "bad"), row, count=1) for row in rows)]))

    print(f"\n{style(f'Average scores: {title}', 'title')}\n")
    scores = average_scores(table)
    # The handler's answers are the same in every repetition: each claim is taken once for the target.
    one_run = table.drop_duplicates("claim_id")
    perfect = perfect_scores([(row.claim_id, {"decision": row.handler, "payout": row.handler_payout}) for row in one_run.itertuples()])
    if "found_fact" in scores:
        perfect["found_fact"] = 1.0
    summary = pd.DataFrame({"average": scores, "perfect_agent": perfect}).reindex(scores.index).round(3).astype(object)
    summary["range"] = [SCORE_GUIDE[name]["range"] for name in summary.index]
    summary["better"] = [SCORE_GUIDE[name]["better"] for name in summary.index]
    print(paint_scores(summary.to_string(na_rep="-"), summary["average"], summary["perfect_agent"]))
    if COLORS_ON:
        print(f"\n{style('Green', 'good')}: the same as the perfect agent. {style('Yellow', 'warning')}: not the same.", end="")
    print("\nperfect_agent is what an agent with all the right answers would get on these claims. What each score means: shared/score_guide.py")
    print(approval_summary(scores["needs_approval"], scores["cost_of_mistakes"], scores["unsupervised_mistakes"]))
