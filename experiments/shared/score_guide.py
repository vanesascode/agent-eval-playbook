"""How to read the scores: what each one means, from what to what it can go, and whether higher or lower is better.

compare_experiments_from_langsmith.py prints the whole guide. The report at the end of an experiment only shows the range
and what is better. The scores themselves are calculated in scoring.py. The ones that an experiment does not have are left out.
"""

from shared.payout_calculator import APPROVAL_LIMIT

LIMIT = f"${APPROVAL_LIMIT:,.0f}"

# score -> what it means, its range, what is better, and why.
SCORE_GUIDE = {
    "accuracy": {
        "means": "share of the claims where the agent got both the decision and the amount right (within $1).",
        "range": "0 to 1",
        "better": "higher",
        "why": "each claim it gets right is one that nobody has to correct. 1 means all of them.",
    },
    "decision_accuracy": {
        "means": "share of the claims where the decision is right, leaving the amount aside.",
        "range": "0 to 1",
        "better": "higher",
        "why": "it is never below accuracy. If it is far above it, the agent decides well but works out the amounts badly.",
    },
    "precision": {
        "means": "of the claims the agent approved, the share that the handler approved too.",
        "range": "0 to 1",
        "better": "higher",
        "why": "when it is low, the agent pays claims that should not be paid. A - or NaN means it approved nothing.",
    },
    "recall": {
        "means": "of the claims the handler approved, the share that the agent approved.",
        "range": "0 to 1",
        "better": "higher",
        "why": "when it is low, customers who should be paid are not. Read it with precision: approving everything gives a recall of 1.",
    },
    "kappa": {
        "means": "how much the agent's decisions agree with the handler's, once the agreement expected by chance is taken away.",
        "range": "-1 to 1",
        "better": "higher",
        "why": "1 is perfect, 0 is no better than chance, and below 0 is worse than chance.",
    },
    "cost_of_mistakes": {
        "means": "the total cost of the mistakes, including those that are under the approval limit and those that are over it.",
        "range": "$0 and up",
        "better": "lower",
        "why": "it is money lost. It is a sum, so only compare runs with the same number of claims.",
    },
    "unsupervised_mistakes": {
        "means": f"the part of the cost of the mistakes that is wrong payments of {LIMIT} or less, which nobody would check.",
        "range": "$0 up to cost_of_mistakes",
        "better": "lower",
        "why": "these mistakes are paid before anyone can stop them. It is also a sum.",
    },
    "needs_approval": {
        "means": f"share of the claims where the agent approved more than {LIMIT}, so a person has to approve them before they are paid.",
        "range": "0 to 1",
        "better": "close to the perfect agent",
        "why": "higher means more work for people, but lower can mean that it did not approve claims it should have.",
    },
    "straight_through": {
        "means": "share of the claims the agent decides without referring them to a person.",
        "range": "0 to 1",
        "better": "close to the perfect agent",
        "why": "lower means that it passes on work it could do. Higher means that it decides claims it should have referred.",
    },
    "found_fact": {
        "means": "of the claims that need a fact from the memory, the share where the agent's searches found it.",
        "range": "0 to 1",
        "better": "higher",
        "why": "without the fact it can only guess. It only exists for an agent with a memory, on claims that need a fact.",
    },
    "llm_cost": {
        "means": "what the calls to the model cost in one run, in dollars.",
        "range": "$0 and up",
        "better": "lower",
        "why": "but only between agents that are right about as often: a cheap agent that makes mistakes ends up expensive. It is also a sum. Careful: a run launched shortly after a similar one can cost much less, because of prompt caching: the provider still has the instructions and the policy saved, and charges less for them.",
    },
    "seconds_per_claim": {
        "means": "what one claim takes on average, in seconds, without the wait for our limit of requests per minute.",
        "range": "0 and up",
        "better": "lower",
        "why": "the customer waits less. Working several claims at once does not lower it. If it goes up, something is slowing the agents down.",
    },
    "slowest_claim": {
        "means": "what the slowest claim took, in seconds.",
        "range": "0 and up",
        "better": "lower",
        "why": "a batch can never take less than this, however many agents work at once.",
    },
    "seconds_per_run": {
        "means": "what the whole batch took, in seconds, from the first claim starting to the last one finishing. It counts all of them, also the ones that failed.",
        "range": "slowest_claim and up",
        "better": "lower",
        "why": "it is what several agents at once improve. Only experiments 6 and 7 have it. It does include the wait for our limit of requests per minute.",
    },
    "replies_429": {
        "means": "times that OpenRouter answered '429 Too Many Requests' on the claims that were answered in the end.",
        "range": "0 and up",
        "better": "lower",
        "why": "each one is a call that had to wait and be made again. Many of them mean too many agents at once.",
    },
    "retried_claims": {
        "means": "claims that failed and had to be tried again (RetryPolicy), and were answered in the end.",
        "range": "0 up to all the claims",
        "better": "lower",
        "why": "the calls of the failed attempt are paid for, and they are not in llm_cost. Only experiments 6 and 7 have it. In 7, only the step that failed is repeated.",
    },
}

# The columns that only the table of --models has.
MODELS_GUIDE = {
    "format_errors": {
        "means": "unusable replies (bad JSON...) that had to be asked for again, summed over the repetitions.",
        "range": "0 and up",
        "better": "lower",
        "why": "each one is a call that is paid for and thrown away.",
    },
    "failed": {
        "means": "claims left with no usable answer, summed over the repetitions.",
        "range": "0 up to all the claims",
        "better": "lower",
        "why": "they are not scored, so with many of them the other scores say little.",
    },
}


def guide_text(guide):
    """The guide in words, to print it under a table."""
    lines = ["How to read each score:"]
    for name, score in guide.items():
        lines.append(f"\n{name}: {score['means']}")
        lines.append(f"    Range: {score['range']}. Better: {score['better']}.")
        lines.append(f"    Why: {score['why']}")
    return "\n".join(lines)
