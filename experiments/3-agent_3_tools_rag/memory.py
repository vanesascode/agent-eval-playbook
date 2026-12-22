"""The agent's long-term memory: Qdrant, a vector database, reached through its MCP server.

  - `prepare_memory` fills the database with the facts of data/knowledge.json. run_langsmith.py calls it before it starts.
  - `open_memory` starts the server and gives a session with its tools: `qdrant-find` (search by meaning) and
    `qdrant-store` (save a text), which is not there in read-only mode.

Everything runs on this computer and is free: `uvx` downloads the server the first time, and the embedding model is a
small one that runs locally. The database is the folder qdrant_data. It can be deleted: the next run makes it again.
"""

import hashlib
import json
import re
import shutil
from pathlib import Path

from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_mcp_adapters.tools import load_mcp_tools

KNOWLEDGE = Path(__file__).parents[2] / "data" / "knowledge.json"
MEMORY = Path(__file__).parent / "qdrant_data"
LOADED = MEMORY / "loaded.txt"  # written last: it says which version of knowledge.json is in the database

SEARCH_TOOL = "qdrant-find"
STORE_TOOL = "qdrant-store"


def open_memory(read_only=True):
    """Start the Qdrant MCP server and open a session with it. Use it with `async with`: the server stops at the end."""
    client = MultiServerMCPClient({
        "memory": {
            "transport": "stdio",
            "command": "uvx",
            # Python 3.12.12: with other versions this server has a known problem (the course notebook pins it too).
            "args": ["--python", "3.12.12", "mcp-server-qdrant@0.8.1"],
            "env": {
                "QDRANT_LOCAL_PATH": str(MEMORY),
                "COLLECTION_NAME": "memory",
                "QDRANT_READ_ONLY": str(read_only).lower(),
                # Only real problems on the terminal, not the start-up messages of a server that starts once for each claim.
                "FASTMCP_LOG_LEVEL": "WARNING",
                "PYTHONWARNINGS": "ignore",
            },
        }
    })
    return client.session("memory")


async def prepare_memory():
    """Fill the database with the facts of knowledge.json, unless it already has exactly those.

    The facts are stored directly, with no model in between (in the notebook, an agent stores them one message at a
    time): it is free, and every fact goes in word for word.
    """
    version = hashlib.sha256(KNOWLEDGE.read_bytes()).hexdigest()
    if LOADED.exists() and LOADED.read_text(encoding="utf-8") == version:
        print("Memory: already loaded")
        return
    # No database yet, or one from another knowledge.json, or a load that was cut short: start again from an empty one.
    if MEMORY.exists():
        shutil.rmtree(MEMORY)
    facts = [entry["fact"] for entry in json.loads(KNOWLEDGE.read_text(encoding="utf-8"))]
    print(f"Memory: storing {len(facts)} facts in Qdrant...")
    async with open_memory(read_only=False) as session:
        # handle_tool_errors=False: a fact that cannot be stored stops the load here, before loaded.txt says it is complete.
        # By default the error would come back as if it were a normal answer, and nobody would notice.
        store = next(tool for tool in await load_mcp_tools(session, handle_tool_errors=False) if tool.name == STORE_TOOL)
        for fact in facts:
            await store.ainvoke({"information": fact})
    LOADED.write_text(version, encoding="utf-8")
    print("Memory: ready")


def facts_found(messages):
    """The facts that the agent's searches brought back, one per line.

    Only what is inside <content>: the server repeats the query in its answer ("Results for the query 'Halden Arc'"),
    and with that text the metric found_fact would be right even when the fact did not come back.
    """
    searches = [message.text for message in messages if message.type == "tool" and message.name == SEARCH_TOOL]
    found = [fact for text in searches for fact in re.findall(r"<content>(.*?)</content>", text, flags=re.DOTALL)]
    return "\n".join(dict.fromkeys(found))  # dict.fromkeys: without repeats, in order
