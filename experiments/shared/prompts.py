"""What the model reads: the instructions, the policy wording and the claim.

A change here changes all the experiments. Run them again before comparing them.
"""

import json

from shared.claims import policies, policy_wording

INSTRUCTIONS = """You are a claims handler at a Travel Insurance company.
Decide the claim you are given, using the policy wording below and the customer's policy record.

Choose one decision:
- approve: the wording covers the claim and the required documents are attached. Work out the payout using section 10.
- decline: the wording does not cover the claim.
- refer: a colleague needs to look at it, because a required document is missing, or the story and the documents disagree, or the wording does not settle the question.
"""

# The lines that each experiment adds to the instructions, for the tools it has.
RECORD_LINE = "\nUse your tools to record your decision.\n"
PAYOUT_TOOL_LINE = "Use the payout tool to work out the payout on an approved claim, and record the payout it returns.\n"


def make_system_prompt(*lines):
    """The instructions, the lines of the experiment and the policy wording."""
    return f"{INSTRUCTIONS}{''.join(lines)}\n{policy_wording}\n"


def make_user_prompt(claim):
    """The customer's policy record and the claim, as JSON."""
    policy = policies[claim["policy_id"]]
    return f"""# Policy record

{json.dumps(policy, indent=2)}

# Claim

{json.dumps(claim, indent=2)}
"""
######### print(f"\n\nThe prompt for one claim:\n\n{make_user_prompt(claims[0])}")
