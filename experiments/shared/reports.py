"""What is shown on the screen: the confusion matrix and the report at the end of an experiment."""

import os

import pandas as pd
import plotly.express as px

from shared.payout_calculator import APPROVAL_LIMIT
from shared.score_guide import SCORE_GUIDE
from shared.scoring import DECISIONS, average_scores, needs_approval, perfect_scores


def show_answer(claim_id, answer):
    """Print the agent's answer to one claim, and whether a person would have to approve it."""
    note = " (needs a person's approval)" if needs_approval(answer) else ""
    print(f"{claim_id}: {answer['decision']} ${answer['payout']:,.2f}{note}")


def show_confusion_matrix(table, title):
    """Draw the confusion matrix, with the handler's decision on each row and the agent's in each column."""
    if os.getenv("NO_PLOTS"):  # run_experiment_with_various_models.py sets it, so that it does not open a browser tab for each run
        return
    matrix = pd.crosstab(table["handler"], table["agent"]).reindex(index=DECISIONS, columns=DECISIONS, fill_value=0)
    fig = px.imshow(matrix, text_auto=True, color_continuous_scale="Blues", labels={"x": "Agent", "y": "Handler", "color": "Claims"}, title=title)
    fig.show()


def approval_summary(waiting, mistakes, unsupervised):
    """The two approval scores, in words."""
    return (
        f"\nApprovals of more than ${APPROVAL_LIMIT:,.0f} need a person's approval: {waiting:.0%} of the claims."
        f"\nOf the ${mistakes:,.2f} that the mistakes cost, ${unsupervised:,.2f} would be paid wrong with nobody checking."
    )


def show_report(table, title):
    """Draw and print the results of one experiment."""
    show_confusion_matrix(table, title)

    print(f"\nClaims where {title} got the decision or the amount wrong:")
    # The rationale column is left out: each one is a whole paragraph and it makes the table too wide for the terminal.
    # The rationales are in LangSmith, and export_rationales_from_langsmith.py puts them in a CSV.
    wrong = table[~table["right"]].assign(payout_diff=lambda t: t["agent_payout"] - t["handler_payout"])
    columns = ["claim_id", "run", "handler", "agent", "handler_payout", "agent_payout", "payout_diff", "mistake_cost", "needs_approval"]
    if table["found_fact"].notna().any():  # only an agent with memory, on claims that need a fact
        columns.append("found_fact")
    print(wrong.sort_values(["claim_id", "run"])[columns].to_string(index=False, float_format=lambda value: f"{value:,.2f}"))

    print(f"\n{title}: average scores")
    scores = average_scores(table)
    # The handler's answers are the same in every repetition: each claim is taken once for the target.
    one_run = table.drop_duplicates("claim_id")
    perfect = perfect_scores([(row.claim_id, {"decision": row.handler, "payout": row.handler_payout}) for row in one_run.itertuples()])
    if "found_fact" in scores:
        perfect["found_fact"] = 1.0
    summary = pd.DataFrame({"average": scores, "perfect_agent": perfect}).reindex(scores.index).round(3).astype(object)
    summary["range"] = [SCORE_GUIDE[name]["range"] for name in summary.index]
    summary["better"] = [SCORE_GUIDE[name]["better"] for name in summary.index]
    print(summary.to_string(na_rep="-"))
    print("\nperfect_agent is what an agent with all the right answers would get on these claims. What each score means: shared/score_guide.py")
    print(approval_summary(scores["needs_approval"], scores["cost_of_mistakes"], scores["unsupervised_mistakes"]))
