"""Add to LangSmith what the people have decided, as the score `person_approved` of each claim.

A decision is saved in the database first, and that is the one that counts. The database also remembers which decisions are in LangSmith.
So the ones that could not be sent (LangSmith failed, or the batch was not scored yet) are sent later.
"""

from database import find_decisions_to_note, mark_as_noted
from shared.colors import style


def send_decisions(pool, client, thread_ids):
    """Send the decisions on these claims that are not in LangSmith yet. Returns how many could not be sent. It never raises an error of LangSmith."""
    decisions = find_decisions_to_note(pool, thread_ids)
    for sent, decision in enumerate(decisions):
        try:
            client.create_feedback(
                decision["langsmith_run_id"],
                key="person_approved",
                score=int(decision["approved"]),
                comment=f"{decision['reviewed_by']}: {decision['reason']}" if decision["reason"] else decision["reviewed_by"],
                session_id=decision["langsmith_project_id"],
                stop_after_attempt=3,
            )
        except Exception as error:  # whatever happens there, the claim is already decided here
            left = len(decisions) - sent
            print(style(f"LangSmith failed ({type(error).__name__}), so these decisions are not noted there: {left}. They are valid all the same. To send them later, use --send with the name of the batch", "warning"))
            return left  # the others would most likely fail too, after a long wait
        # If the program is cut short right here, the note is sent again another day. A repeated note is better than a lost one.
        mark_as_noted(pool, decision["thread_id"], decision["langsmith_run_id"])
    if decisions:
        print(f"Decisions noted in LangSmith: {len(decisions)}")
    return 0
