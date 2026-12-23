"""Running an agent on one claim (experiments 1, 2 and 3)."""

import time

from shared.model import call_cost, waited_so_far
from shared.prompts import make_user_prompt
from shared.reports import show_answer
from shared.tools import recorded


def run_agent(agent, claim): # AGENT_ACTION
    """Run an agent on one claim and return its decision, with the cost of its model calls."""
    # Stopwatch: we note the time and how long the limiter has made us wait so far, to measure only what the model takes.
    waited, start = waited_so_far(), time.time()
    result = agent.invoke({"messages": [{"role": "user", "content": make_user_prompt(claim)}]})
    # Total seconds minus what the limiter made us wait = what the model really took (`speed` column).
    seconds = time.time() - start - (waited_so_far() - waited)
    return build_answer(claim, result["messages"], seconds)


def build_answer(claim, messages, seconds):
    """The answer that gets scored, once the agent has finished: the decision it recorded on the claim, with the cost and the seconds."""
    # If the agent never called record_decision, the claim would go to a handler: count it as a referral. - dict.get(k, d) returns recorded[k] if k is in the dictionary, or d if it is not
    answer = recorded.get(claim["claim_id"], {"decision": "refer", "payout": 0.0, "rationale": "Nothing recorded"})
    # The cost is what OpenRouter charged for the model calls (it comes in each AI message). Messages that are not from the AI (system, user, tool) are ignored.
    cost = call_cost(messages)
    show_answer(claim["claim_id"], answer)
    return {**answer, "cost": cost, "seconds": round(seconds, 2)}
