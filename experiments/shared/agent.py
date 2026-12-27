"""Running an agent on one claim (experiments 2, 3, 4 and 6)."""

from shared.model import call_cost, measure_calls
from shared.prompts import make_user_prompt
from shared.reports import show_answer
from shared.tools import recorded


def run_agent(agent, claim): # AGENT_ACTION
    """Run an agent on one claim and return its decision, with the cost of its model calls."""
    with measure_calls() as meter:  # the stopwatch: what the model really takes, without the wait for our limiter
        result = agent.invoke({"messages": [{"role": "user", "content": make_user_prompt(claim)}]})
    return build_answer(claim, result["messages"], meter)


def build_answer(claim, messages, meter):
    """The answer that gets scored, once the agent has finished: the decision it recorded on the claim, with the cost, the seconds and the 429s (`meter`, from measure_calls)."""
    # If the agent never called record_decision, the claim would go to a handler: count it as a referral. - dict.get(k, d) returns recorded[k] if k is in the dictionary, or d if it is not
    answer = recorded.get(claim["claim_id"], {"decision": "refer", "payout": 0.0, "rationale": "Nothing recorded"})
    # The cost is what OpenRouter charged for the model calls (it comes in each AI message). Messages that are not from the AI (system, user, tool) are ignored.
    cost = call_cost(messages)
    show_answer(claim["claim_id"], answer)
    return {**answer, "cost": cost, "seconds": round(meter.seconds, 2), "replies_429": meter.replies_429}
