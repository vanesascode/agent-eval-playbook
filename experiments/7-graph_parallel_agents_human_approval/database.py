"""The Postgres database (Supabase): LangGraph's checkpoints, and the tables of batches, people's decisions and payments.

Everything is in a schema of its own, `agent_evals_parallel`, so that these claims do not get into the lists of experiment 5.
The payments are not real: a payment is only a row in a table.
"""

import os
from contextlib import contextmanager

import psycopg
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

SCHEMA = "agent_evals_parallel"

# How many connections there can be at once, for all the agents. The free plan of Supabase takes 15 in session mode.
# There can be more agents than connections: a connection is only busy for the moment it takes to save a step.
MAX_CONNECTIONS = 10

# The first number of our locks (only_one_program), so that they are not mixed up with those of other programs. Any number will do.
LOCKS = 7007

# LangGraph asks for the first three. `search_path` makes agent_evals_parallel the schema of every query.
CONNECTION_SETTINGS = {
    "autocommit": True,
    "prepare_threshold": 0,
    "row_factory": dict_row,
    "options": f"-c search_path={SCHEMA}",
    "connect_timeout": 15,
}

# Which claims each batch has, and the thread of each one. It is written before the work starts: if the program is cut short,
# it is how we know which claims were missing, and which model it was using. The two langsmith columns are filled in at the end:
# they say which row of the experiment is this claim. noted_run_id is the row that already has the person's decision. If the batch
# is scored again, the claim has a new row, the two ids are different, and we know that the decision has to be noted there too.
CREATE_BATCH_CLAIMS = """
CREATE TABLE IF NOT EXISTS batch_claims (
    thread_id TEXT PRIMARY KEY,
    batch_id TEXT NOT NULL,
    claim_id TEXT NOT NULL,
    model TEXT NOT NULL,
    langsmith_run_id UUID,
    langsmith_project_id UUID,
    noted_run_id UUID,
    created_at TIMESTAMPTZ DEFAULT now()
)
"""

CREATE_REVIEWS = """
CREATE TABLE IF NOT EXISTS reviews (
    thread_id TEXT PRIMARY KEY,
    approved BOOLEAN NOT NULL,
    reviewed_by TEXT NOT NULL,
    reason TEXT NOT NULL,
    reviewed_at TIMESTAMPTZ DEFAULT now()
)
"""

CREATE_PAYMENTS = """
CREATE TABLE IF NOT EXISTS payments (
    thread_id TEXT PRIMARY KEY,
    claim_id TEXT NOT NULL,
    amount NUMERIC NOT NULL,
    approved_by TEXT,
    paid_at TIMESTAMPTZ DEFAULT now()
)
"""


@contextmanager
def open_database():
    """The connections with the database, with the tables ready. Use it with `with`: they are closed at the end."""
    url = os.getenv("DATABASE_URL")
    if not url:
        raise SystemExit(
            "DATABASE_URL is missing: experiment 7 saves its state in a Postgres database.\n"
            "In Supabase: Connect > Direct > Session pooler. Copy that address, with your password in it, to DATABASE_URL in .env"
        )
    try:
        conninfo_to_dict(url)  # it only reads the address, without connecting
    except psycopg.ProgrammingError:  # its message is not shown: it could have a part of the password
        raise SystemExit("DATABASE_URL is not a valid address. It has to look like postgresql://user:password@host:5432/postgres. Check it in .env") from None
    try:
        # One connection first: if something is wrong, the reason is clear. A pool would only say that it ran out of time.
        with psycopg.connect(url, **CONNECTION_SETTINGS) as connection:
            connection.execute(f"CREATE SCHEMA IF NOT EXISTS {SCHEMA}")
            connection.execute(CREATE_BATCH_CLAIMS)
            connection.execute(CREATE_REVIEWS)
            connection.execute(CREATE_PAYMENTS)
            PostgresSaver(connection).setup()  # LangGraph's own tables. It does nothing if they are already there
    except psycopg.OperationalError as error:
        raise SystemExit(
            f"Could not connect to the database: {' '.join(str(error).split())}\n"
            "What to check: that the Supabase project is not paused (a free one pauses after a week without use), that DATABASE_URL "
            "is the Session pooler address, and that the password in it is right"
        ) from None
    with ConnectionPool(url, kwargs=CONNECTION_SETTINGS, min_size=1, max_size=MAX_CONNECTIONS) as pool:
        yield pool


def save_batch(pool, batch_id, claim_ids, model):
    """Note the claims of a new batch, each one with its own thread, for example CLM-1317-3fa9c2d1. model: its name and its reasoning."""
    with pool.connection() as connection, connection.cursor() as cursor:
        cursor.executemany(
            "INSERT INTO batch_claims (thread_id, batch_id, claim_id, model) VALUES (%s, %s, %s, %s)",
            [(f"{claim_id}-{batch_id}", batch_id, claim_id, model) for claim_id in claim_ids],
        )


def find_batch(pool, batch_id):
    """The claims of a batch, with their threads: {claim_id: thread_id}. Empty if there is no such batch."""
    with pool.connection() as connection:
        rows = connection.execute("SELECT claim_id, thread_id FROM batch_claims WHERE batch_id = %s ORDER BY claim_id", (batch_id,)).fetchall()
    return {row["claim_id"]: row["thread_id"] for row in rows}


def find_batch_model(pool, batch_id):
    """The model a batch was launched with, or None if there is no such batch."""
    with pool.connection() as connection:
        row = connection.execute("SELECT model FROM batch_claims WHERE batch_id = %s LIMIT 1", (batch_id,)).fetchone()
    return row and row["model"]


class BatchRunning(Exception):
    """Another program is working this batch."""


@contextmanager
def only_one_program(pool, batch_id):
    """Do not let two programs work the same batch: they would pay for the same calls to the model, and could decide different things.

    It is a lock of Postgres (an "advisory lock"). It belongs to the connection: if the program is cut short, the connection is closed
    and the lock goes with it. A column in a table would stay as "running" for ever.
    """
    with pool.connection() as connection:
        if not connection.execute("SELECT pg_try_advisory_lock(%s, hashtext(%s)) AS taken", (LOCKS, batch_id)).fetchone()["taken"]:
            raise BatchRunning(f"Batch {batch_id} is being worked by another program. If that one has just been cut short, wait a minute and try again")
        try:
            yield
        finally:
            try:
                connection.execute("SELECT pg_advisory_unlock(%s, hashtext(%s))", (LOCKS, batch_id))
            except psycopg.Error:
                pass  # the connection was lost, and the lock with it. The answers of the batch must not be lost for this


def is_batch_running(pool, batch_id):
    """Whether some program is working the batch at this moment."""
    with pool.connection() as connection:
        return connection.execute(
            """
            SELECT EXISTS (
                SELECT 1 FROM pg_locks WHERE locktype = 'advisory' AND granted AND classid = %s::int4::oid AND objid = hashtext(%s)::oid
                AND database = (SELECT oid FROM pg_database WHERE datname = current_database())
            ) AS running
            """,
            (LOCKS, batch_id),
        ).fetchone()["running"]


def find_latest_batches(pool, limit):
    """The latest batches, the newest first: their id, when they were launched, and how many claims they have, are scored in LangSmith, a person has decided and are paid."""
    with pool.connection() as connection:
        return connection.execute(
            """
            SELECT batch_id, min(batch_claims.created_at) AS created_at, count(*) AS claims, count(langsmith_run_id) AS scored,
                count(reviews.thread_id) AS reviewed, count(payments.thread_id) AS paid
            FROM batch_claims LEFT JOIN reviews USING (thread_id) LEFT JOIN payments USING (thread_id)
            GROUP BY batch_id ORDER BY min(batch_claims.created_at) DESC LIMIT %s
            """,
            (limit,),
        ).fetchall()


def save_langsmith_rows(pool, langsmith_rows):
    """Note which row of a LangSmith experiment is each claim. langsmith_rows: a list of (run id, project id, thread id)."""
    with pool.connection() as connection, connection.cursor() as cursor:
        cursor.executemany("UPDATE batch_claims SET langsmith_run_id = %s, langsmith_project_id = %s WHERE thread_id = %s", langsmith_rows)


def count_scored(pool, batch_id):
    """How many claims of a batch are scored in LangSmith."""
    with pool.connection() as connection:
        return connection.execute("SELECT count(langsmith_run_id) AS scored FROM batch_claims WHERE batch_id = %s", (batch_id,)).fetchone()["scored"]


def find_decisions_to_note(pool, thread_ids):
    """The people's decisions on these claims that are not in LangSmith yet. The claims of a batch that has not been scored are left out."""
    with pool.connection() as connection:
        return connection.execute(
            """
            SELECT thread_id, approved, reviewed_by, reason, langsmith_run_id, langsmith_project_id
            FROM reviews JOIN batch_claims USING (thread_id)
            WHERE thread_id = ANY(%s) AND langsmith_run_id IS NOT NULL AND noted_run_id IS DISTINCT FROM langsmith_run_id
            ORDER BY thread_id
            """,
            (list(thread_ids),),
        ).fetchall()


def mark_as_noted(pool, thread_id, run_id):
    """Remember that the person's decision is already in that row of LangSmith."""
    with pool.connection() as connection:
        connection.execute("UPDATE batch_claims SET noted_run_id = %s WHERE thread_id = %s", (run_id, thread_id))


def find_started_threads(pool, batch_id):
    """The ids of the threads of a batch that have some step saved."""
    with pool.connection() as connection:
        rows = connection.execute(
            "SELECT DISTINCT thread_id FROM checkpoints WHERE thread_id IN (SELECT thread_id FROM batch_claims WHERE batch_id = %s)", (batch_id,)
        ).fetchall()
    return {row["thread_id"] for row in rows}


def save_review_once(pool, thread_id, approved, reviewed_by, reason):
    """Save what a person has decided on a claim, unless somebody had decided already. Returns the decision that stands: the first one.

    If two people decide at the same moment, the primary key only lets one in. So the claim cannot be paid for one and rejected for the other.
    """
    with pool.connection() as connection:
        connection.execute(
            "INSERT INTO reviews (thread_id, approved, reviewed_by, reason) VALUES (%s, %s, %s, %s) ON CONFLICT (thread_id) DO NOTHING",
            (thread_id, approved, reviewed_by, reason),
        )
        return connection.execute("SELECT approved, reviewed_by, reason FROM reviews WHERE thread_id = %s", (thread_id,)).fetchone()


def pay_once(pool, thread_id, claim_id, amount, approved_by):
    """Pay a claim, unless it has been paid already. Returns whether it has been paid now.

    If the program stops in the middle of a payment, LangGraph runs that step again. The thread id is the primary key,
    so the database itself does not let the same payment in twice.

    The same claim in another batch has another thread, so it is paid again: without that, an experiment could not be repeated.
    In a real system, the key would be the claim.
    """
    with pool.connection() as connection:
        cursor = connection.execute(
            "INSERT INTO payments (thread_id, claim_id, amount, approved_by) VALUES (%s, %s, %s, %s) ON CONFLICT (thread_id) DO NOTHING",
            (thread_id, claim_id, amount, approved_by),
        )
        return cursor.rowcount == 1


def find_payments(pool, batch_id):
    """The payments of a batch: {thread_id: payment}."""
    with pool.connection() as connection:
        rows = connection.execute(
            "SELECT * FROM payments WHERE thread_id IN (SELECT thread_id FROM batch_claims WHERE batch_id = %s)", (batch_id,)
        ).fetchall()
    return {row["thread_id"]: row for row in rows}


def delete_batch(pool, batch_id):
    """Delete everything saved about one batch: its checkpoints, its reviews, its payments and its list of claims."""
    threads = list(find_batch(pool, batch_id).values())
    saver = PostgresSaver(pool)
    for thread_id in threads:
        saver.delete_thread(thread_id)
    with pool.connection() as connection:
        connection.execute("DELETE FROM reviews WHERE thread_id = ANY(%s)", (threads,))
        connection.execute("DELETE FROM payments WHERE thread_id = ANY(%s)", (threads,))
        connection.execute("DELETE FROM batch_claims WHERE batch_id = %s", (batch_id,))
