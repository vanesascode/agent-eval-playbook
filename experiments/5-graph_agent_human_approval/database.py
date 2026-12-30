"""The Postgres database (Supabase): where LangGraph saves its checkpoints, and the table of payments.

Everything is in a schema of its own, `agent_evals`, so it does not touch any other table of the project.
The payments are not real: a payment is only a row in a table.
"""

import os
from contextlib import contextmanager

import psycopg
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

SCHEMA = "agent_evals"

# LangGraph asks for the first three. `search_path` makes agent_evals the schema of every query.
CONNECTION_SETTINGS = {
    "autocommit": True,
    "prepare_threshold": 0,
    "row_factory": dict_row,
    "options": f"-c search_path={SCHEMA}",
    "connect_timeout": 15,
}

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
            "DATABASE_URL is missing: experiment 5 saves its state in a Postgres database.\n"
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
            connection.execute(CREATE_PAYMENTS)
            PostgresSaver(connection).setup()  # LangGraph's own tables. It does nothing if they are already there
    except psycopg.OperationalError as error:
        raise SystemExit(
            f"Could not connect to the database: {' '.join(str(error).split())}\n"
            "What to check: that the Supabase project is not paused (a free one pauses after a week without use), that DATABASE_URL "
            "is the Session pooler address, and that the password in it is right"
        ) from None
    # A pool, because LangGraph can still be saving in the background while a node writes its payment.
    with ConnectionPool(url, kwargs=CONNECTION_SETTINGS, min_size=1, max_size=4) as pool:
        yield pool


def show_database(pool):
    """Ask the database something and print where it is and that it answers. The user and the password are not printed."""
    with pool.connection() as connection:
        tables = connection.execute("SELECT count(*) AS total FROM information_schema.tables WHERE table_schema = %s", (SCHEMA,)).fetchone()["total"]
        print(f"Database OK: connected to {connection.info.host}, schema {SCHEMA}, {tables} tables ready")


def pay_once(pool, thread_id, claim_id, amount, approved_by):
    """Pay a claim, unless it has been paid already. Returns whether it has been paid now.

    If the program stops in the middle of a payment, LangGraph runs that step again. The thread id is the primary key,
    so the database itself does not let the same payment in twice.
    """
    with pool.connection() as connection:
        cursor = connection.execute(
            "INSERT INTO payments (thread_id, claim_id, amount, approved_by) VALUES (%s, %s, %s, %s) ON CONFLICT (thread_id) DO NOTHING",
            (thread_id, claim_id, amount, approved_by),
        )
        return cursor.rowcount == 1


def find_payments(pool, thread_id):
    """The payments of one thread: none or one."""
    with pool.connection() as connection:
        return connection.execute("SELECT * FROM payments WHERE thread_id = %s", (thread_id,)).fetchall()


def find_waiting_threads(pool, limit=50):
    """The ids of the threads that are paused, the latest first.

    LangGraph has no function for this. When a graph pauses, it saves a row in checkpoint_writes with the channel
    `__interrupt__`. A thread is waiting if its last checkpoint has that row, unless somebody has approved it already: then it also has
    `branch:to:pay`, and it was cut short before the next checkpoint (find_unpaid_threads).
    """
    with pool.connection() as connection:
        rows = connection.execute(
            """
            SELECT last.thread_id
            FROM (SELECT DISTINCT ON (thread_id) thread_id, checkpoint_id FROM checkpoints ORDER BY thread_id, checkpoint_id DESC) AS last
            WHERE EXISTS (
                SELECT 1 FROM checkpoint_writes AS writes
                WHERE writes.thread_id = last.thread_id AND writes.checkpoint_id = last.checkpoint_id AND writes.channel = '__interrupt__'
            ) AND NOT EXISTS (
                SELECT 1 FROM checkpoint_writes AS writes
                WHERE writes.thread_id = last.thread_id AND writes.checkpoint_id = last.checkpoint_id AND writes.channel = 'branch:to:pay'
            )
            ORDER BY last.checkpoint_id DESC
            LIMIT %s
            """,
            (limit,),
        ).fetchall()
    return [row["thread_id"] for row in rows]


def find_unpaid_threads(pool, limit=50):
    """The ids of the threads that were cut short after the decision to approve, the latest first: they are not paid, and nobody would notice.

    When the next step is `pay`, LangGraph saves `branch:to:pay` in the checkpoint. It is still in the last one if that step never finished.
    But LangGraph saves each step in two goes: first its result, in checkpoint_writes, and then the checkpoint. If the program is cut short
    between the two, what comes next (`pay`, or `approval`) is only in checkpoint_writes.
    """
    with pool.connection() as connection:
        rows = connection.execute(
            """
            SELECT last.thread_id
            FROM (SELECT DISTINCT ON (thread_id) thread_id, checkpoint_id, checkpoint FROM checkpoints ORDER BY thread_id, checkpoint_id DESC) AS last
            WHERE (last.checkpoint->'channel_values' ? 'branch:to:pay' OR EXISTS (
                SELECT 1 FROM checkpoint_writes AS writes
                WHERE writes.thread_id = last.thread_id AND writes.checkpoint_id = last.checkpoint_id AND writes.channel IN ('branch:to:pay', 'branch:to:approval')
            )) AND NOT EXISTS (SELECT 1 FROM payments WHERE payments.thread_id = last.thread_id)
            ORDER BY last.checkpoint_id DESC
            LIMIT %s
            """,
            (limit,),
        ).fetchall()
    return [row["thread_id"] for row in rows]


def delete_thread(pool, thread_id):
    """Delete everything saved about one thread: its checkpoints and its payment."""
    PostgresSaver(pool).delete_thread(thread_id)
    with pool.connection() as connection:
        connection.execute("DELETE FROM payments WHERE thread_id = %s", (thread_id,))
