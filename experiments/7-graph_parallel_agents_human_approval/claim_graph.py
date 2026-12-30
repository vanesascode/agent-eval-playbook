"""The graph of ONE claim. It is the one of experiment 5, and a person can also say no. Each claim has its own thread.

    agent <-> tools          the model works with the payout calculator
      |
    decide                   the model gives its decision. This is the answer that gets scored
      |
      |-- decline, refer ----------------------> end
      |-- approve, up to $1,000 -----> pay ----> end
      |-- approve, over $1,000 --> approval      it stops here until a person decides
                                      |-- the person approves it --> pay --> end
                                      |-- the person rejects it ----------> end

The graph that works many claims at once is in dispatcher.py.
"""

from typing import Annotated, TypedDict

from langchain_core.messages import HumanMessage
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode
from langgraph.prebuilt.tool_node import ToolInvocationError
from langgraph.types import Command, interrupt

from database import pay_once, save_review_once
from shared.model import call_cost
from shared.prompts import make_user_prompt
from shared.scoring import needs_approval
from shared.tools import calculate_payout


class ClaimState(TypedDict):
    """What the graph keeps for one claim. It is what each checkpoint saves."""

    messages: Annotated[list, add_messages]  # add_messages: a step adds its messages to the list, it does not replace it
    claim_id: str
    decision: str
    payout: float
    rationale: str
    decision_cost: float  # what the call of the decide step cost. The other calls are in messages, with their cost
    format_errors: int
    # What the person decided. A claim that did not need a person does not have these three.
    approved: bool
    reviewed_by: str
    review_reason: str


def explain_tool_error(error: Exception):
    """Tell the model what is wrong with its call to a tool, so that it can correct it.

    By default, ToolNode only does it when an argument has the wrong type. With a policy that does not exist, the claim would fail, and it
    could never be finished: the wrong call is already saved, so it would be repeated every time.
    """
    if isinstance(error, ToolInvocationError):
        return error.message
    if isinstance(error, KeyError):
        return f"{error} does not exist. Check the policy id in the claim and call the tool again"
    raise error


def build_claim_graph(pool, call_agent, call_decision):
    """The graph of one claim, ready to run.

    Build one for each claim. The PostgresSaver inside it only attends to one step at a time: with a single one for all,
    the agents would queue up to save their steps.

    pool: the database (database.py).
    call_agent: takes the messages and returns the model's next one, with or without calls to the tools.
    call_decision: takes the messages and the claim id, and returns the decision, the payout, the rationale and the cost.
    """

    def agent(state: ClaimState):
        """Call the model with the conversation so far."""
        return {"messages": [call_agent(state["messages"])]}

    def decide(state: ClaimState):
        """Turn the agent's work into a decision."""
        answer = call_decision(state["messages"], state["claim_id"])
        return {
            "decision": answer["decision"],
            "payout": answer["payout"],
            "rationale": answer["rationale"],
            "decision_cost": answer["cost"],
            "format_errors": answer["format_errors"],
        }

    def approval(state: ClaimState):
        """Wait for a person to approve or reject the payout."""
        # interrupt() saves the state and stops the graph. When the graph is resumed, this step runs again from the top
        # and interrupt() returns the person's answer. That is why the payment is not here but in a step of its own.
        return interrupt({"claim_id": state["claim_id"], "payout": state["payout"], "rationale": state["rationale"]})

    def pay(state: ClaimState, config: RunnableConfig):
        """Pay the claim. It changes nothing in the state."""
        pay_once(pool, config["configurable"]["thread_id"], state["claim_id"], state["payout"], state.get("reviewed_by"))

    def after_agent(state: ClaimState):
        """Run the tools the model asked for, or move on to the decision."""
        return "tools" if state["messages"][-1].tool_calls else "decide"

    def after_decide(state: ClaimState):
        """Pay an approval, or ask a person first. The rule of the $1,000 is the same one that scores all the experiments."""
        if state["decision"] != "approve" or state["payout"] <= 0:
            return END
        return "approval" if needs_approval(state) else "pay"

    def after_approval(state: ClaimState):
        """Pay only what the person has approved."""
        return "pay" if state["approved"] else END

    builder = StateGraph(ClaimState)
    builder.add_node("agent", agent)
    builder.add_node("tools", ToolNode([calculate_payout], handle_tool_errors=explain_tool_error))
    builder.add_node("decide", decide)
    builder.add_node("approval", approval)
    builder.add_node("pay", pay)

    builder.add_edge(START, "agent")
    builder.add_conditional_edges("agent", after_agent, ["tools", "decide"])
    builder.add_edge("tools", "agent")
    builder.add_conditional_edges("decide", after_decide, ["approval", "pay", END])
    builder.add_conditional_edges("approval", after_approval, ["pay", END])
    builder.add_edge("pay", END)
    return builder.compile(checkpointer=PostgresSaver(pool))


def thread_config(thread_id):
    """How LangGraph is told which thread to use."""
    return {"configurable": {"thread_id": thread_id}}


def is_waiting(snapshot):
    """Whether the claim is stopped until a person decides. snapshot: what graph.get_state returns."""
    return bool(snapshot.interrupts)


def is_cut_short(snapshot):
    """Whether the claim was left half done: it has steps to run, and it is not waiting for anybody."""
    # Why `tasks` and not `next`: LangGraph saves each step in two goes, first its result and then the checkpoint. If the program
    # is cut short between the two, `next` is empty, as if the claim had ended, but `tasks` still has the step.
    return bool(snapshot.tasks) and not is_waiting(snapshot)


def work_until_done_or_waiting(graph, claim, thread_id):
    """Work a claim until it ends or needs a person, and return how it is left. If it was left half done, it goes on from its last saved step.

    durability="sync": each step is saved before the next one starts.
    """
    config = thread_config(thread_id)
    before = graph.get_state(config)
    if not before.values:
        graph.invoke({"messages": [HumanMessage(make_user_prompt(claim))], "claim_id": claim["claim_id"]}, config, durability="sync")
    elif is_cut_short(before):
        graph.invoke(None, config, durability="sync")  # None: no new input, go on with what is saved
    return graph.get_state(config)


class CannotReview(Exception):
    """A person's decision that cannot be accepted. The message says why."""


def review(pool, graph, thread_id, approved, reviewed_by, reason=""):
    """Give a waiting claim the decision of a person. The graph goes on: it pays the claim, or ends without paying it.

    Returns the decision that stands. It is another person's if they were quicker: the first one counts.
    """
    if not reviewed_by.strip():
        raise CannotReview("The name of the person who decides is missing")
    if not approved and not reason.strip():
        raise CannotReview("To reject a payment, a reason is needed")
    snapshot = graph.get_state(thread_config(thread_id))
    if not snapshot.values:
        raise CannotReview("There is no claim with this name. It has to be the whole name, as the list of its batch shows it")
    if is_cut_short(snapshot):
        raise CannotReview("It was left half done. It has to be finished first (--finish)")
    if not is_waiting(snapshot):
        decided_by = snapshot.values.get("reviewed_by")
        reason_why = f"{decided_by} {'approved' if snapshot.values['approved'] else 'rejected'} it already" if decided_by else "it did not need one"
        raise CannotReview(f"It is not waiting for a person: {reason_why}")
    decision = save_review_once(pool, thread_id, approved, reviewed_by.strip(), reason.strip())
    graph.invoke(
        Command(resume={"approved": decision["approved"], "reviewed_by": decision["reviewed_by"], "review_reason": decision["reason"]}),
        thread_config(thread_id),
        durability="sync",
    )
    return decision


def answer_from(snapshot, thread_id):
    """The agent's answer, which is what gets scored. What a person decides later does not change it."""
    state = snapshot.values
    return {
        "decision": state["decision"],
        "payout": state["payout"],
        "rationale": state["rationale"],
        "cost": call_cost(state["messages"]) + state["decision_cost"],
        "format_errors": state["format_errors"],
        "thread_id": thread_id,  # to find this claim in the database from LangSmith
        "waiting_for_approval": is_waiting(snapshot),
    }
