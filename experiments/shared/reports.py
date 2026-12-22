"""What is shown on the screen: the confusion matrix and the report at the end of an experiment."""

import os

import pandas as pd
import plotly.express as px

from shared.scoring import DECISIONS, average_scores


def show_confusion_matrix(table, title):
    """Draw the confusion matrix, with the handler's decision on each row and the agent's in each column."""
    if os.getenv("NO_PLOTS"):  # run_experiment_with_various_models.py sets it, so that it does not open a browser tab for each run
        return
    matrix = pd.crosstab(table["handler"], table["agent"]).reindex(index=DECISIONS, columns=DECISIONS, fill_value=0)
    fig = px.imshow(matrix, text_auto=True, color_continuous_scale="Blues", labels={"x": "Agent", "y": "Handler", "color": "Claims"}, title=title)
    fig.show()


def show_report(table, title):
    """Draw and print the results of one experiment."""
    show_confusion_matrix(table, title)

    print(f"\nClaims where {title} got the decision or the amount wrong:")
    # The rationale column is left out: each one is a whole paragraph and it makes the table too wide for the terminal.
    # The rationales are in LangSmith, and export_rationales_from_langsmith.py puts them in a CSV.
    wrong = table[~table["right"]].assign(payout_diff=lambda t: t["agent_payout"] - t["handler_payout"])
    columns = ["claim_id", "run", "handler", "agent", "handler_payout", "agent_payout", "payout_diff", "mistake_cost"]
    if table["found_fact"].notna().any():  # only an agent with memory, on claims that need a fact
        columns.append("found_fact")
    print(wrong.sort_values(["claim_id", "run"])[columns].to_string(index=False, float_format=lambda value: f"{value:,.2f}"))

    print(f"\n{title}: average scores")
    print(average_scores(table).round(3))
