# Experiment 4: an agent with a memory (RAG)

English | [Español](README_ES.md) | [Main guide](../../README.md)

Every command is run from the `experiments` folder.

The agent in experiment 4 can search a memory with the 33 facts in `data/knowledge.json`. It's in Qdrant, a **vector database**. Next to each text it stores a vector: 384 numbers that represent its meaning. That way the agent can search by meaning and not only by exact words.

It is created automatically the first time you run the experiment, in half a minute, inside `4-agent_calculator_rag/qdrant_data`. It runs on your computer and it's free. Don't run this experiment twice at the same time, for example from two terminals, because the database only allows one program to have it open.

An SQL viewer isn't much use for reading it, because the text and the vector are stored together in binary format. That's what `show_memory.py` is for: it doesn't call any paid model and it only reads.

To know whether the memory is right, check two things.

**1. That everything is stored.** This command lists the facts and compares them with the original ones, in `data/knowledge.json`. It has to say `OK` at the end:

```
uv run 4-agent_calculator_rag/show_memory.py
```

**2. That searching brings back the right fact.** Write a search and you'll see the 10 most similar facts, the same ones the agent would get:

```
uv run 4-agent_calculator_rag/show_memory.py "storm near Cancun"
```

```
0.60  National Hurricane Center, August 18, 2026: Tropical Storm Tobias has formed in the western Caribbean...
0.38  National Hurricane Center, June 30, 2026: Tropical Storm Nadia has formed in the southern Gulf of Mexico...
0.36  National Hurricane Center, July 9, 2026: Tropical Storm Marisol has formed east of the Leeward Islands...
```

The number is the similarity: the higher it is, the closer in meaning. Here the right fact comes first, well ahead of the rest. The facts are in English, so search in English.

These two commands go without `python`, unlike the others.

**A correct memory isn't enough: the agent also has to search well.** If it searches for "Halden Arc", the fact about that device comes first. If it searches with a vague description, the fact may not make the top 10. That's what `found_fact` measures. If yours is low, open the claim in LangSmith, see what text the agent used in `qdrant-find`, and try it here.

## How the agent connects to the memory: MCP

MCP (*Model Context Protocol*) is a standard way of giving tools to an agent. A separate program, the **MCP server**, offers the tools, and the agent uses them without knowing how they work inside. It's like a plug: if both sides follow the standard, they fit.

In this repo only experiment 4 uses it. The other tools, `record_decision` and `calculate_payout`, are Python functions written in `shared/tools.py`. We didn't write the memory search: it comes ready-made in Qdrant's official MCP server.

```
agent  →  qdrant-find("Halden Arc")  →  Qdrant MCP server  →  qdrant_data
agent  ←  the 10 most similar facts  ←  Qdrant MCP server  ←  qdrant_data
```

1. **Start the server.** `memory.py` starts it on your computer with `uvx`, which downloads it the first time. There is nothing to install or sign up for.
2. **Get the tools.** `load_mcp_tools` asks the server what it offers and turns it into normal tools for the agent.
3. **Use them.** The agent decides when to call `qdrant-find` and what to search for, just as it decides when to use the calculator.

The server also offers `qdrant-store`, for saving facts. It's only used to fill the memory. During the experiment the server starts in read-only mode, a new one for each claim, so the agent can't change the memory.
