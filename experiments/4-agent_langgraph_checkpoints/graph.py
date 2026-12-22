"""The agent as a LangGraph graph. After every step, its state is saved in Postgres (a checkpoint).

    agent <-> tools          the same loop as experiment 2: the model works with the payout calculator
      |
    decide                   the model gives its decision. This is the answer that gets scored
      |
      |-- decline, refer ----------------------> end
      |-- approve, up to $1,000 -----> pay ----> end
      |-- approve, over $1,000 --> approval ---> pay ---> end
                                   (it stops here until a person approves it)
"""

import uuid
from typing import Annotated, TypedDict

from langchain_core.messages import HumanMessage
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode
from langgraph.types import Command, interrupt

from database import pay_once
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
    approved_by: str


def build_graph(pool, call_agent, call_decision):
    """The graph, ready to run.

    pool: the database (database.py).
    call_agent: takes the messages and returns the model's next one, with or without calls to the tools.
    call_decision: takes the messages and the claim id, and returns the decision, the payout, the rationale and the cost.

    The calls to the model come from outside so that show_checkpoints.py and check_durability.py can use this same graph for free.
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
        """Wait for a person to approve the payout."""
        # interrupt() saves the state and stops the graph. When the graph is resumed, this step runs again from the top
        # and interrupt() returns the person's answer. That is why the payment is not here but in a step of its own.
        answer = interrupt({"claim_id": state["claim_id"], "payout": state["payout"], "rationale": state["rationale"]})
        return {"approved_by": answer["approved_by"]}

    def pay(state: ClaimState, config: RunnableConfig):
        """Pay the claim. It changes nothing in the state."""
        pay_once(pool, config["configurable"]["thread_id"], state["claim_id"], state["payout"], state.get("approved_by"))

    def after_agent(state: ClaimState):
        """Run the tools the model asked for, or move on to the decision."""
        return "tools" if state["messages"][-1].tool_calls else "decide"

    def after_decide(state: ClaimState):
        """Pay an approval, or ask a person first. The rule of the $1,000 is the same one that scores all the experiments."""
        if state["decision"] != "approve" or state["payout"] <= 0:
            return END
        return "approval" if needs_approval(state) else "pay"

    builder = StateGraph(ClaimState)
    builder.add_node("agent", agent)
    builder.add_node("tools", ToolNode([calculate_payout]))
    builder.add_node("decide", decide)
    builder.add_node("approval", approval)
    builder.add_node("pay", pay)

    builder.add_edge(START, "agent")
    builder.add_conditional_edges("agent", after_agent, ["tools", "decide"])
    builder.add_edge("tools", "agent")
    builder.add_conditional_edges("decide", after_decide, ["approval", "pay", END])
    builder.add_edge("approval", "pay")
    builder.add_edge("pay", END)
    return builder.compile(checkpointer=PostgresSaver(pool))


def show_graph(graph):
    """Print a drawing of the graph, made by LangGraph from its real steps and connections."""
    print(f"\nThe agent's graph:\n\n{graph.get_graph().draw_ascii()}")
    print("\n*** it always goes that way   ... it depends on what the agent decides\n")


def new_thread_id(claim_id):
    """The name under which everything about a claim is saved, for example CLM-1317-3fa9c2d1.

    It is different every time. With the claim id alone, repeating an experiment would go on with the old conversation,
    and the agent would see the answer it gave before.
    """
    return f"{claim_id}-{uuid.uuid4().hex[:8]}"


def thread_config(thread_id):
    """How LangGraph is told which thread to use."""
    return {"configurable": {"thread_id": thread_id}}


def start(graph, claim, thread_id):
    """Run the graph on a claim until it ends or needs a person. durability="sync": each step is saved before the next one starts."""
    state = {"messages": [HumanMessage(make_user_prompt(claim))], "claim_id": claim["claim_id"]}
    return graph.invoke(state, thread_config(thread_id), durability="sync")


def carry_on(graph, thread_id):
    """Go on with a thread that was cut short, from its last checkpoint."""
    return graph.invoke(None, thread_config(thread_id), durability="sync")


def approve(graph, thread_id, approved_by):
    """Give a paused thread the approval of a person. The graph goes on and pays the claim."""
    return graph.invoke(Command(resume={"approved_by": approved_by}), thread_config(thread_id), durability="sync")
