# Experimento 4: un agente con memoria (RAG)

[English](README.md) | Español | [Guía principal](../../README_ES.md)

Todos los comandos se lanzan desde la carpeta `experiments`.

El agente del experimento 4 puede buscar en una memoria con los 33 datos de `data/knowledge.json`. Está en Qdrant, una **base de datos vectorial**. Junto a cada texto guarda un vector: 384 números que representan su significado. Así el agente puede buscar por significado y no solo por palabras exactas.

Se crea sola la primera vez que lanzas el experimento, en medio minuto, dentro de `4-agent_calculator_rag/qdrant_data`. Funciona en tu ordenador y es gratis. No lances este experimento dos veces a la vez, por ejemplo desde dos terminales, porque la base de datos solo admite un programa abierto.

Un visor de SQL no sirve de mucho para leerla, porque el texto y el vector van juntos en formato binario. Para eso está `show_memory.py`, que no llama a ningún modelo de pago y solo lee.

Para saber si la memoria está bien, comprueba dos cosas.

**1. Que esté todo guardado.** Este comando lista los datos y los compara con los originales, los de `data/knowledge.json`. Al final tiene que poner `OK`:

```
uv run 4-agent_calculator_rag/show_memory.py
```

**2. Que al buscar salga lo correcto.** Escribe una búsqueda y verás los 10 datos más parecidos, los mismos que recibiría el agente:

```
uv run 4-agent_calculator_rag/show_memory.py "storm near Cancun"
```

```
0.60  National Hurricane Center, August 18, 2026: Tropical Storm Tobias has formed in the western Caribbean...
0.38  National Hurricane Center, June 30, 2026: Tropical Storm Nadia has formed in the southern Gulf of Mexico...
0.36  National Hurricane Center, July 9, 2026: Tropical Storm Marisol has formed east of the Leeward Islands...
```

El número es el parecido: cuanto más alto, más cerca en significado. Aquí el dato correcto sale primero y con ventaja. Los datos están en inglés, así que busca en inglés.

Estos dos comandos van sin `python`, a diferencia de los demás.

**Una memoria correcta no basta: el agente también tiene que buscar bien.** Si busca «Halden Arc», el dato de ese aparato sale el primero. Si busca con una descripción vaga, puede quedar fuera de los 10. Eso es lo que mide `found_fact`. Si te sale baja, abre el claim en LangSmith, mira qué texto usó el agente en `qdrant-find` y pruébalo aquí.

## Cómo se conecta el agente a la memoria: MCP

MCP (*Model Context Protocol*) es una forma estándar de dar herramientas a un agente. Un programa aparte, el **servidor MCP**, ofrece las herramientas, y el agente las usa sin saber cómo están hechas por dentro. Es como un enchufe: si los dos lados siguen el estándar, encajan.

En este repo solo se usa en el experimento 4. Las otras herramientas, `record_decision` y `calculate_payout`, son funciones de Python escritas en `shared/tools.py`. La búsqueda en la memoria no la hemos programado: viene hecha en el servidor MCP oficial de Qdrant.

```
agente  →  qdrant-find("Halden Arc")  →  servidor MCP de Qdrant  →  qdrant_data
agente  ←  los 10 datos más parecidos  ←  servidor MCP de Qdrant  ←  qdrant_data
```

1. **Arrancar el servidor.** `memory.py` lo pone en marcha en tu ordenador con `uvx`, que lo descarga la primera vez. No hay que instalar ni contratar nada.
2. **Obtener las herramientas.** `load_mcp_tools` le pregunta al servidor qué ofrece y lo convierte en herramientas normales para el agente.
3. **Usarlas.** El agente decide cuándo llamar a `qdrant-find` y qué buscar, igual que decide cuándo usar la calculadora.

El servidor ofrece también `qdrant-store`, para guardar datos. Solo se usa al llenar la memoria. Durante el experimento se arranca en modo de solo lectura, uno nuevo para cada claim, y así el agente no puede cambiar la memoria.
