# /// script
# requires-python = "==3.12.12"
# dependencies = ["mcp-server-qdrant==0.8.1"]
# ///
"""Look inside the agent's memory (the Qdrant database in qdrant_data). It is free: no model is called.

From experiments/ (without `python`: uv reads the lines at the top and uses the same Qdrant version as the agent):

    uv run 4-agent_calculator_rag/show_memory.py                          every fact stored, checked against knowledge.json
    uv run 4-agent_calculator_rag/show_memory.py "storm near Cancun"      what the agent gets if it searches for that

The database is there once experiment 4 has been run. This script reads a copy of it, so it cannot change anything.
"""

import json
import shutil
import sys
import tempfile
from pathlib import Path

try:
    from fastembed import TextEmbedding
    from qdrant_client import QdrantClient
except ImportError:
    raise SystemExit("Run it without `python`: uv run 4-agent_calculator_rag/show_memory.py")

KNOWLEDGE = Path(__file__).parents[2] / "data" / "knowledge.json"
MEMORY = Path(__file__).parent / "qdrant_data"
COLLECTION = "memory"

# The same as the Qdrant MCP server uses by default, so that the results are the ones the agent gets.
EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
VECTOR = "fast-all-minilm-l6-v2"  # the name the server gives to the vectors of that model
SEARCH_LIMIT = 10


def show_facts(database):
    """Print every fact stored, and whether they are the same as in knowledge.json."""
    points, _ = database.scroll(COLLECTION, limit=10_000)
    stored = sorted(point.payload["document"] for point in points)
    for number, fact in enumerate(stored, start=1):
        print(f"{number:>3}. {fact}")
    expected = sorted(entry["fact"] for entry in json.loads(KNOWLEDGE.read_text(encoding="utf-8")))
    if stored == expected:
        print(f"\nOK: {len(stored)} facts, the same as in knowledge.json")
    else:
        print(f"\nDIFFERENT: {len(stored)} facts here and {len(expected)} in knowledge.json. Running experiment 4 loads them again")


def search(database, text):
    """Print the facts closest in meaning to a text, with how similar they are (the higher, the closer)."""
    vector = next(iter(TextEmbedding(EMBEDDING_MODEL).query_embed(text))).tolist()
    for point in database.query_points(COLLECTION, query=vector, using=VECTOR, limit=SEARCH_LIMIT).points:
        print(f"{point.score:.2f}  {point.payload['document']}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if not (MEMORY / "loaded.txt").exists():
        raise SystemExit("There is no memory yet: run experiment 4 first (4-agent_calculator_rag/run_langsmith.py)")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        copy = Path(folder) / "qdrant_data"
        shutil.copytree(MEMORY, copy, ignore=shutil.ignore_patterns(".lock"))
        database = QdrantClient(path=str(copy))
        text = " ".join(sys.argv[1:])
        if text:
            search(database, text)
        else:
            show_facts(database)
        database.close()
