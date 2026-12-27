"""The scores: whether each answer is right, what each mistake costs, and the summary of a whole run."""

import pandas as pd

from shared.payout_calculator import over_approval_limit

DECISIONS = ["approve", "decline", "refer"]
WRONGFUL_DECLINE = 1500  # cost ($) of declining a claim the handler approved or referred
NEEDLESS_REFERRAL = 50  # cost ($) of referring a claim the handler decided


def is_right(answer, expected):
    """True when the decision matches the handler's and the payout is within a dollar."""
    return answer["decision"] == expected["decision"] and abs(answer["payout"] - expected["payout"]) <= 1


def mistake_cost(answer, expected):
    """What the agent's answer costs the travel insurance company, against the handler's decision."""
    if answer["decision"] == expected["decision"]:
        return abs(answer["payout"] - expected["payout"]) if answer["decision"] == "approve" else 0
    if answer["decision"] == "decline":
        return WRONGFUL_DECLINE
    if answer["decision"] == "approve":
        return answer["payout"]
    return NEEDLESS_REFERRAL


def needs_approval(answer):
    """Whether a person has to approve the payout before it is paid: the agent approved the claim, for more than the limit.

    It is not a referral. In a referral the agent does not know what to do. Here it has decided, but it is a lot of money.
    The code applies the rule, not the model: the model cannot forget it or skip it.
    """
    return answer["decision"] == "approve" and over_approval_limit(answer["payout"])


def unsupervised_mistake(answer, expected):
    """What a wrong payment costs when no person sees it before it is paid. It is the part of `mistake_cost` that nobody would stop.

    0 when nothing is paid (a decline or a referral), or when a person has to approve it: we assume that person sees the mistake.
    """
    if answer["decision"] != "approve" or needs_approval(answer):
        return 0
    return mistake_cost(answer, expected)


def found_fact(answer, expected):
    """For a claim that needs a fact from the knowledge base, whether the agent's searches brought it back.

    None when it does not apply: the claim needs no fact, or the agent has no memory (experiments 1, 2 and 3).
    """
    if not expected.get("needs") or "retrieved" not in answer:
        return None
    return all(fact in answer["retrieved"] for fact in expected["needs"])


def kappa(table):
    """Cohen's kappa for the agent's decisions against the handlers'."""

    # table["agent"] and table["handler"] are Series (columns) - == between two Series compares them element by element (by position in the index) and returns another Series of booleans: True where they match - .mean() on booleans treats True as 1 and False as 0, so it gives the proportion of matches. It is the accuracy of the decision (decision_accuracy). If 7 out of 10 match, it is 0.7:
    observed = (table["agent"] == table["handler"]).mean()
    ### This is plain accuracy: the agent got 70% right.
# ┌───────┬─────────┬─────────┬────────┐
# │ claim │ handler │ agent   │ match? │
# ├───────┼─────────┼─────────┼────────┤
# │ 1     │ approve │ approve │ ✅     │
# ├───────┼─────────┼─────────┼────────┤
# │ 2     │ approve │ approve │ ✅     │
# ├───────┼─────────┼─────────┼────────┤
# │ 3     │ approve │ approve │ ✅     │
# ├───────┼─────────┼─────────┼────────┤
# │ 4     │ approve │ approve │ ✅     │
# ├───────┼─────────┼─────────┼────────┤
# │ 5     │ approve │ refer   │ ❌     │
# ├───────┼─────────┼─────────┼────────┤
# │ 6     │ refer   │ refer   │ ✅     │
# ├───────┼─────────┼─────────┼────────┤
# │ 7     │ refer   │ refer   │ ✅     │
# ├───────┼─────────┼─────────┼────────┤
# │ 8     │ refer   │ approve │ ❌     │
# ├───────┼─────────┼─────────┼────────┤
# │ 9     │ decline │ decline │ ✅     │
# ├───────┼─────────┼─────────┼────────┤
# │ 10    │ decline │ approve │ ❌     │
# └───────┴─────────┴─────────┴────────┘

    # value_counts() counts how many times each value appears. With normalize=True it returns proportions instead of counts - The result is a Series whose index is the decisions and whose values add up to 1. For example: approve 0.6, refer 0.3, decline 0.1. - Important: it only includes the decisions that appear. If the agent never declined, decline is not in the index.
    agent_share = table["agent"].value_counts(normalize=True)
    # The same for the handlers:
    handler_share = table["handler"].value_counts(normalize=True)
    ### Each column adds up to 1. This answers: "how often does each of them use each decision?"
# ┌──────────┬────────────────────────────┬──────────────────────────────┐
# │ decision │ agent (count → proportion) │ handler (count → proportion) │
# ├──────────┼────────────────────────────┼──────────────────────────────┤
# │ approve  │ 6 → 0.6                    │ 5 → 0.5                      │
# ├──────────┼────────────────────────────┼──────────────────────────────┤
# │ refer    │ 3 → 0.3                    │ 3 → 0.3                      │
# ├──────────┼────────────────────────────┼──────────────────────────────┤
# │ decline  │ 1 → 0.1                    │ 2 → 0.2                      │
# └──────────┴────────────────────────────┴──────────────────────────────┘

    # Goes through the three decisions in the constant DECISIONS - Series.get(k, 0) works like dict.get: it returns the value if the label exists, or 0 if not. This solves the problem mentioned above: a decision the agent never chose adds 0 - For each decision it multiplies the probability that the agent chooses it by the probability that the handler does. If both chose at random and independently, that would be the probability of them agreeing on that decision - sum(...) over the generator expression adds up the three. It is the agreement expected by chance.
    expected = sum(agent_share.get(decision, 0) * handler_share.get(decision, 0) for decision in DECISIONS)
# ┌──────────┬─────────────────┬────────┐
# │ decision │ agent × handler │ result │
# ├──────────┼─────────────────┼────────┤
# │ approve  │ 0.6 × 0.5       │ 0.30   │
# ├──────────┼─────────────────┼────────┤
# │ decline  │ 0.1 × 0.2       │ 0.02   │
# ├──────────┼─────────────────┼────────┤
# │ refer    │ 0.3 × 0.3       │ 0.09   │
# ├──────────┼─────────────────┼────────┤
# │          │ sum             │ 0.41   │
# └──────────┴─────────────────┴────────┘

    # - Numerator, 0.7 − 0.41 = 0.29: the agent got 70% right, but it would have got 41% without looking at anything. What it really adds is the difference: 29 points. - Denominator, 1 − 0.41 = 0.59: the most that could be added on top of chance. Perfect is 100%, and chance already gives 41%, so 59 points are possible. - Quotient: out of the 59 possible points, the agent gets 29. That is 49% of the way from "chance" to "perfect".
    return (observed - expected) / (1 - expected)
    ### observed = 0.7
    # expected = 0.41000000000000003

    # (0.7 - 0.41000000000000003) / (1 - 0.41000000000000003)
    # = 0.29 / 0.59
    # = 0.49152542372881347 (the final result of the KAPPA function)


def score_table(pairs):
    """One row for each claim in a run: the agent's answer beside the handler's, with the scores.

    `pairs` is a list of (claim_id, agent's output, handler's expected output).
    langsmith_run.py builds it from LangSmith's results.
    """
    rows = []
    for claim_id, answer, expected in pairs:
        attempts = answer.get("attempts")
        rows.append({
            "claim_id": claim_id,
            "handler": expected["decision"],
            "agent": answer["decision"],
            "handler_payout": expected["payout"],
            "agent_payout": answer["payout"],
            "right": is_right(answer, expected),
            "mistake_cost": mistake_cost(answer, expected),
            "needs_approval": needs_approval(answer),
            "unsupervised_mistake": unsupervised_mistake(answer, expected),
            "found_fact": found_fact(answer, expected),
            "llm_cost": answer["cost"],
            "rationale": answer["rationale"],
            "seconds": answer.get("seconds"),
            "replies_429": answer.get("replies_429"),
            # Only experiment 6 saves its attempts: when each one started and finished. The others work one claim at a time.
            "tries": len(attempts) if attempts else None,
            "started": pd.Timestamp(attempts[0]["started"]) if attempts else None,
            "finished": pd.Timestamp(attempts[-1]["finished"]) if attempts else None,
        })
    return pd.DataFrame(rows).sort_values("claim_id")

# takes the table of one run (one row per claim) and sums it up in a dictionary with 10 scores, plus the ones that only some runs have (found_fact, and the ones of time and retries). It is the summary sent to LangSmith as the scores of the run, and the one average_scores averages when you repeat the experiment
def run_scores(table):
    """The scores for a whole run."""
    # - agent_approvals: the claims the agent approved.
    # - handler_approvals: the claims the handler approved.
    # They are needed for precision and recall, which only look at the approvals.
    agent_approvals = table[table["agent"] == "approve"]
    handler_approvals = table[table["handler"] == "approve"]
    scores = {
        "decision_accuracy": (table["agent"] == table["handler"]).mean(), # 0.7
        "accuracy": table["right"].mean(), # same decision and a payout within $1. It is stricter than the one above. In the example: 0.7, because we assume the payouts match.
        "precision": (agent_approvals["handler"] == "approve").mean(), # Of the claims the agent approved, what proportion the handler approved too. It answers "when the agent approves, is it right?". The agent approved 6 and the handler only 4 of them: 4/6 = 0.67.
        "recall": (handler_approvals["agent"] == "approve").mean(), # Of the claims the handler approved, what proportion the agent approved. It answers "of what should be approved, how much did it find?". The handler approved 5 and the agent 4 of them: 4/5 = 0.8.
        "kappa": kappa(table), # 0.49
        "cost_of_mistakes": table["mistake_cost"].sum(), # In the example: $50 for needlessly referring claim 5, plus what was overpaid on claims 8 and 10.
        "unsupervised_mistakes": table["unsupervised_mistake"].sum(), # The part of cost_of_mistakes that is wrong payments of up to $1,000: they are paid and no person sees them.
        "needs_approval": table["needs_approval"].mean(), # Proportion of claims that wait for a person's approval, because the agent approved more than $1,000. Read it with the one above: it is the work that this safety costs.
        "straight_through": (table["agent"] != "refer").mean(), # Proportion of claims the agent decides without referring them (the ones that need approval count as decided). It is a measure of autonomy: an agent that refers everything never makes a mistake, but scores 0. In the example, the agent referred 3 out of 10: 0.7.
        "llm_cost": table["llm_cost"].sum(), # The sum of what the calls to the model cost in the whole run, in dollars.
    }
    found = table["found_fact"].dropna()
    if len(found):  # no claim of the "harder" dataset needs a fact, so there the score does not exist
        scores["found_fact"] = found.astype(float).mean()

    def known(column):  # whether every claim has that number. The perfect agent does not: being right has no known time
        return table[column].notna().all()

    if known("seconds"):
        scores["seconds_per_claim"] = table["seconds"].mean()  # what ONE claim takes, on average. Working several at once does not change it
        scores["slowest_claim"] = table["seconds"].max()
    if known("started"):
        # What the WHOLE batch takes, from the start of the first claim to the end of the last. This is what goes down with several at once.
        scores["seconds_per_run"] = (table["finished"].max() - table["started"].min()).total_seconds()
    if known("replies_429"):
        scores["replies_429"] = table["replies_429"].sum()
    if known("tries"):
        scores["retried_claims"] = (table["tries"] > 1).sum()  # claims that RetryPolicy had to start again
    return scores


def perfect_scores(expected_answers):
    """The scores of an agent that answers exactly like the handler: the target for each score on these claims.

    `expected_answers` is a list of (claim_id, handler's expected output). It has no llm_cost: being right has no known price.
    """
    pairs = [
        (claim_id, {"decision": expected["decision"], "payout": expected["payout"], "cost": 0, "rationale": "", "retrieved": expected.get("needs", [])}, expected)
        for claim_id, expected in expected_answers
    ]
    scores = run_scores(score_table(pairs))
    del scores["llm_cost"]
    return pd.Series(scores)


def average_scores(table):
    """The scores for each run of an experiment, averaged over the runs."""
    return pd.DataFrame([run_scores(run_table) for _, run_table in table.groupby("run")]).mean()
