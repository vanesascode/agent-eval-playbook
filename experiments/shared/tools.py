"""The tools that more than one agent uses."""

from typing import Literal

from langchain_core.tools import tool

from shared.claims import policies
from shared.payout_calculator import Benefit, Line, Payout, work_out_payout

# Decisions recorded by the agent's tool, keyed by claim id. `build_answer` (agent.py) reads the answer from here.
recorded = {}


@tool(parse_docstring=True)
def record_decision(claim_id: str, rationale: str, decision: Literal["approve", "decline", "refer"], payout: float) -> str:
    """Record the decision on a claim in the claims system.

    Args:
        claim_id: The claim's id
        rationale: 2-3 sentences to explain the decision along with the relevant section of the policy
        decision: The decision on the claim
        payout: The amount to pay in US dollars, or 0 for a decline or a referral
    """
    # 2 business rules (THESE MESSAGES ARE FOR THE MODEL, NOT FOR THE USER!):
    if claim_id in recorded:
        # The model cannot correct itself: if a decision is already recorded, it cannot change it. So it has to be careful and not contradict itself.
        return f"A decision is already recorded on {claim_id}, and decisions are final"
    if decision == "approve" and payout <= 0:
        # The model sees the message and can try again with another amount.
        return "An approval needs a payout above zero"
    recorded[claim_id] = {"decision": decision, "payout": payout, "rationale": rationale}
    return f"Recorded {decision} on {claim_id}"


@tool(parse_docstring=True)
def calculate_payout(policy_id: str, benefit: Benefit, lines: list[Line], paid_by_others: float = 0.0) -> Payout | str:
    """Work out the payout on an approved claim with the company's payout rules.

    Args:
        policy_id: The customer's policy id
        benefit: The benefit the claim is paid under
        lines: The covered items and expenses, one for each line of the claim, with any excluded ones left out. A pair or a set counts as one item
        paid_by_others: Anything a carrier, hotel or other party has paid or refunded for the same loss

    Returns:
        The calculation, the payout and whether it needs sign-off
    """
    if policy_id not in policies:
        # The model sees the message and can correct itself. An error here would make the whole claim fail.
        return f"There is no policy {policy_id}. Check the policy id in the claim and call the tool again"
    return work_out_payout(policies[policy_id], benefit, lines, paid_by_others)
