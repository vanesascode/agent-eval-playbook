# agent-eval-playbook

[English](README.md) | Español

Cuando construyes un agente de IA, probarlo un par de veces a mano no te dice si funciona bien, ni si el último cambio lo ha mejorado. Para saberlo hace falta una evaluación (un *eval*): le das al agente una lista fija de casos con la respuesta correcta ya conocida, y mides cuántos acierta.

Este repo es un ejemplo completo de cómo hacerlo. El caso es una aseguradora de viajes: el agente lee una reclamación (un *claim*) y decide si la aprueba (`approve`), la rechaza (`decline`) o la pasa a una persona (`refer`). Si la aprueba, también calcula cuánto hay que pagar. Después comparamos su respuesta con la que dio un tramitador humano.

## Los experimentos

Hay cinco versiones del agente. Cada una añade una sola cosa a otra más sencilla, y así se puede ver qué aporta cada pieza.

| Carpeta | Qué prueba |
| --- | --- |
| `1-llm_call` | Una sola pregunta al modelo, sin agente ni herramientas |
| `2-agent_basic` | Un agente con una herramienta para registrar su decisión |
| `3-agent_calculator` | El anterior, más una calculadora de pagos |
| `4-agent_calculator_rag` | El anterior, más una memoria donde buscar datos (RAG) |
| `5-graph_agent_human_approval` | El 3, sin la memoria, hecho con LangGraph: guarda cada paso y se para si hace falta una firma |

**El nombre de la carpeta es el nombre del experimento.** Es el que usas en todos los comandos, y también el que aparece en LangSmith.

## Preparar el repo

1. Copia `.env.example` como `.env` y rellena tus claves. Necesitas la de [OpenRouter](https://openrouter.ai), con saldo, para llamar a los modelos, y la de [LangSmith](https://smith.langchain.com), la plataforma donde se guardan los resultados.
2. Instala las dependencias con `uv sync`.
3. Entra en la carpeta `experiments`. **Todos los comandos de esta guía se lanzan desde ahí.**

```
cd experiments
```

## Tu primera evaluación

Cada lanzamiento llama a un modelo de pago. Para gastar lo mínimo mientras pruebas, abre `shared/settings.py` y pon `TINY = True` (usa 5 claims en lugar de 25) y `N_TIMES = 1` (una sola repetición).

Después, lanza el experimento más sencillo:

```
uv run python 1-llm_call/run_langsmith.py
```

El script sube los claims a LangSmith, pide al modelo una decisión para cada uno y la compara con la del tramitador. Al terminar verás en la terminal los claims que falló y las notas medias. El detalle de cada caso queda guardado en LangSmith.

Los demás se lanzan igual, cambiando la carpeta.

## Elegir los claims

Hay dos conjuntos de 25 claims (*datasets*), `harder` y `even-harder`. Si no dices nada, se usa el que ponga en `DEFAULT_DATASET`, en `shared/settings.py`. Para usar otro en un solo comando, añade `--dataset`.

- **`harder`**: sus claims se resuelven con la póliza y lo que cuenta el cliente.
- **`even-harder`**: es más difícil. En 19 de sus claims falta un dato, como qué tipo de aparato es un «Halden Arc» o cuándo se anunció una tormenta. Es el que conviene para el experimento 4, el único que puede buscar esos datos.

```
uv run python 4-agent_calculator_rag/run_langsmith.py --dataset even-harder
```

La opción funciona igual en todos los comandos de esta guía.

## Comparar experimentos

Supón que quieres saber si la calculadora de pagos mejora al agente. Primero lanza los dos experimentos, sin y con ella:

```
uv run python 2-agent_basic/run_langsmith.py
uv run python 3-agent_calculator/run_langsmith.py
```

Después compáralos:

```
uv run python compare_experiments_from_langsmith.py 2-agent_basic 3-agent_calculator
```

Sale una tabla con una fila por experimento y una columna por nota. Esta es una versión recortada, con números inventados:

```
                     accuracy  cost_of_mistakes  llm_cost
2-agent_basic            0.60            2100.0     0.020
3-agent_calculator       0.88             350.0     0.025
```

Aquí la calculadora habría merecido la pena: el agente acierta más y sus errores cuestan mucho menos, a cambio de gastar un poco más en el modelo.

Puedes comparar más de dos experimentos a la vez. Por ejemplo, los tres primeros:

```
uv run python compare_experiments_from_langsmith.py 1-llm_call 2-agent_basic 3-agent_calculator
```

Al comparar se usa el mismo dataset por defecto que al lanzar, el de `DEFAULT_DATASET`. Si lanzaste los experimentos con `--dataset`, pon la misma opción al comparar. Y si lanzaste uno con 5 claims y otro con 25, solo se puntúan los que respondieron los dos.

### Si has lanzado el mismo experimento varias veces

Es lo normal: lanzas `3-agent_calculator` hoy, cambias de modelo y mañana lo lanzas otra vez. LangSmith no borra el resultado anterior, guarda los dos. Entonces, cuando escribes `3-agent_calculator` al comparar, ¿cuál de los dos se usa?

**Se usa siempre el más reciente.** Si lo lanzaste con varias repeticiones (`N_TIMES`), se hace la media de todas. Si es el que quieres, no necesitas saber nada más y puedes saltarte el resto de este apartado.

Si quieres otro, tienes que escribir más parte de su nombre. Para ver los nombres de todos los resultados guardados, lanza este comando sin nada detrás (o con `--dataset`, para ver los de otro dataset):

```
uv run python export_rationales_from_langsmith.py
```

Imagina que te salen estos tres:

```
3-agent_calculator-openai-gpt-6-luna-none-b0b83a5a      (lunes)
3-agent_calculator-openai-gpt-6-luna-none-71c2e9d4      (martes)
3-agent_calculator-meta-muse-ember-high-3fa90c18        (miércoles)
```

El nombre lleva el experimento, el modelo (`openai-gpt-6-luna`), su nivel de razonamiento (`none`) y un código aleatorio que lo hace único. Los días no aparecen en la lista: los hemos añadido para el ejemplo. Según lo que escribas, se usa uno u otro:

| Escribes | Se usa | Por qué |
| --- | --- | --- |
| `3-agent_calculator` | el del miércoles | es el más reciente de los tres |
| `3-agent_calculator-openai-gpt-6-luna-none` | el del martes | es el más reciente con ese modelo y ese nivel |
| `3-agent_calculator-openai-gpt-6-luna-none-b0b83a5a` | el del lunes | es el nombre completo, y solo hay uno así (si había más repeticiones, no hace la media) |

Esto también sirve para comparar el mismo experimento con dos modelos distintos:

```
uv run python compare_experiments_from_langsmith.py 3-agent_calculator-openai-gpt-6-luna-none 3-agent_calculator-meta-muse-ember-high
```

## Entender las notas

Empieza por estas tres:

- **`accuracy`**: en qué proporción de claims acertó la decisión y también el importe. `0.8` es un 80 %.
- **`cost_of_mistakes`**: cuánto dinero costarían sus errores. No todos pesan igual: rechazar por error cuenta 1.500 $, y pasar un caso a una persona sin necesidad, 50 $.
- **`llm_cost`**: lo que costaron las llamadas al modelo, en dólares.

Las demás ayudan a entender por qué falla:

| Nota | Qué pregunta responde |
| --- | --- |
| `decision_accuracy` | ¿Cuántas decisiones acierta, sin mirar el importe? |
| `precision` | Cuando aprueba, ¿hace bien en aprobar? |
| `recall` | De lo que había que aprobar, ¿cuánto aprueba? |
| `kappa` | ¿Acierta más de lo que acertaría por azar? 1 es perfecto y 0 es como el azar. |
| `straight_through` | ¿Qué parte de los claims decide sin usar `refer`? |
| `needs_approval` | ¿Qué parte de los claims tiene que firmar una persona antes de pagar? |
| `unsupervised_mistakes` | ¿Cuánto dinero pagaría mal sin que nadie lo revise? |
| `found_fact` | ¿Encontró en su memoria el dato que necesitaba? Solo sale en el experimento 4 con `even-harder`. |

### Qué nota es buena

| Nota | De… a… | Mejor | Por qué |
| --- | --- | --- | --- |
| `accuracy` | 0 a 1 | Alta | Cada acierto es un claim que nadie tiene que corregir. |
| `decision_accuracy` | 0 a 1 | Alta | Nunca es menor que `accuracy`. Si es mucho mayor, el agente decide bien pero calcula mal los importes. |
| `precision` | 0 a 1 | Alta | Si es baja, paga claims que no debería. |
| `recall` | 0 a 1 | Alta | Si es baja, deja sin pagar a clientes con derecho. Mírala junto a `precision`: aprobarlo todo da un `recall` de 1. |
| `kappa` | -1 a 1 | Alta | 1 es perfecto, 0 es como el azar y por debajo de 0 es peor que el azar. |
| `cost_of_mistakes` | 0 $ en adelante | Baja | Es dinero perdido. |
| `unsupervised_mistakes` | 0 $ hasta `cost_of_mistakes` | Baja | Se paga antes de que alguien pueda pararlo. |
| `needs_approval` | 0 a 1 | Cerca del agente perfecto | Más alta es más trabajo para las personas; más baja puede ser que no aprobó claims que debía. |
| `straight_through` | 0 a 1 | Cerca del agente perfecto | Más baja, pasa trabajo que podía hacer. Más alta, decide claims que debía pasar a una persona. |
| `found_fact` | 0 a 1 | Alta | Sin el dato, el agente solo puede adivinar. |
| `llm_cost` | 0 $ en adelante | Baja | Solo entre agentes que aciertan parecido: uno barato que se equivoca sale caro. |

`cost_of_mistakes`, `unsupervised_mistakes` y `llm_cost` son sumas: compara solo lanzamientos con el mismo número de claims.

**El agente perfecto** es el que acertaría todo. Sirve de meta para las dos notas en las que lo ideal no es ni el máximo ni el mínimo. Con los 25 claims sacaría:

| Dataset | `needs_approval` | `straight_through` |
| --- | --- | --- |
| `harder` | 0.48 | 0.76 |
| `even-harder` | 0.20 | 0.92 |

No hace falta que te lo aprendas: al comparar, sale en la fila `(perfect agent)`, y debajo de la tabla se explica cada nota.

### Los pagos de más de 1.000 $ necesitan una firma

En una aseguradora real, un agente no debería pagar mucho dinero sin que nadie lo mire. Por eso todos los experimentos siguen la misma regla: si el agente aprueba más de 1.000 $, una persona tiene que firmarlo antes de pagar. No es lo mismo que `refer`:

| Qué pasa | Qué se hace | Quién lo elige |
| --- | --- | --- |
| El agente lo tiene claro y son 1.000 $ o menos | Se paga | El agente |
| El agente lo tiene claro, pero son más de 1.000 $ | Una persona revisa y firma | El código, siempre |
| El agente no sabe qué hacer (`refer`) | Una persona lo decide | El agente |
| El seguro no lo cubre (`decline`) | Se rechaza | El agente |

La regla la aplica el código y no el modelo, que podría olvidarla. En los experimentos 1 a 4 no hay nadie firmando: solo marcan qué claims lo necesitarían. El 5 sí se para y espera. La respuesta del agente sigue siendo `approve` con su importe, así que las demás notas no cambian.

De ahí salen dos notas que conviene leer juntas. **`unsupervised_mistakes`** es la parte de `cost_of_mistakes` que nadie vería a tiempo: los pagos equivocados de 1.000 $ o menos. **`needs_approval`** es el trabajo que cuesta esa seguridad. Por ejemplo, con estos errores:

| Error del agente | `cost_of_mistakes` | `unsupervised_mistakes` |
| --- | --- | --- |
| Paga 1.836 $ en vez de 1.336 $ | 500 $ | 0 $, lo ve quien firma |
| Paga 400 $ y había que rechazar | 400 $ | 400 $, no lo ve nadie |
| Usa `refer` en un caso que estaba claro | 50 $ | 0 $, no se paga nada |

Suponemos que quien firma se da cuenta del error, y en la vida real no siempre pasa. El límite es `APPROVAL_LIMIT`, en `shared/payout_calculator.py`.

### Cuántas veces lanzarlo

El mismo modelo puede responder distinto cada vez, así que no te fíes de una sola ejecución ni de 5 claims. Para sacar conclusiones, usa `TINY = False` y `N_TIMES = 3`.

## Leer por qué decidió cada cosa

Las notas dicen cuánto falla el agente, pero no por qué. Para eso, este comando crea un CSV con la decisión del tramitador, la del agente y la explicación que dio cada uno:

```
uv run python export_rationales_from_langsmith.py 3-agent_calculator
```

Los nombres funcionan igual que al comparar, y también puedes poner varios para verlos lado a lado. El fichero se guarda en `experiments/` y su nombre empieza por `rationales_`.

## Mirar la memoria del experimento 4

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

### Cómo se conecta el agente a la memoria: MCP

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

## Los checkpoints del experimento 5

El agente del experimento 5 trabaja con la misma calculadora que el 3, pero escrito como un grafo de LangGraph: una serie de pasos conectados. Después de cada paso guarda su estado (un *checkpoint*) en una base de datos Postgres de [Supabase](https://supabase.com), que tiene un plan gratuito.

```
agent ⇄ tools → decide → ¿aprueba más de 1.000 $? ─ sí → approval (espera a una persona) → pay
                                                  └ no → pay
```

Si es `refer` o `decline`, termina después de `decide`, sin pagar nada. Los pagos no son reales: cada uno es solo una fila en una tabla.

Esto aporta dos cosas que los demás no tienen. **Se para de verdad** cuando hace falta una firma, y puede esperar horas o días. Y **si el programa se corta**, continúa desde el último paso guardado.

### Prepararlo

1. Crea un proyecto en Supabase, con una contraseña de solo letras y números. También sirve uno que ya tengas: todo se guarda en un esquema propio, `agent_evals`.
2. Pulsa **Connect**, luego **Direct**, y elige **Session pooler**. Copia la dirección y pon tu contraseña donde dice `[YOUR-PASSWORD]`.
3. Pégala en tu `.env`, en `DATABASE_URL`.

Las tablas se crean solas. Un proyecto gratuito se pausa tras una semana sin uso; si no conecta, míralo en Supabase.

### Lanzarlo y compararlo

```
uv run python 5-graph_agent_human_approval/run_langsmith.py --dataset harder
uv run python compare_experiments_from_langsmith.py 3-agent_calculator 5-graph_agent_human_approval --dataset harder
```

La nota se pone en `decide`, así que un claim puntúa aunque se quede esperando la firma. `harder` es el dataset con más pagos altos: 12 de 25, frente a 5 en `even-harder`.

**Compáralo con el 3, y espera notas parecidas.** El agente sabe lo mismo: guardar los pasos no le da información nueva. Si salen parecidas, es buena señal: has añadido pausas y recuperación sin empeorar las decisiones. `speed` incluye el tiempo de guardar en la base de datos.

### Ver los claims que esperan y aprobarlos

El primer comando lista los que esperan, el segundo enseña los pasos guardados de uno, y el tercero lo aprueba y lo paga.

```
uv run python 5-graph_agent_human_approval/show_checkpoints.py
uv run python 5-graph_agent_human_approval/show_checkpoints.py CLM-1317-3fa9c2d1
uv run python 5-graph_agent_human_approval/show_checkpoints.py CLM-1317-3fa9c2d1 --approve "Dana"
```

Firmar y pagar son dos pasos. Si el programa se corta justo entre los dos, la firma queda guardada pero el claim no se paga. La lista lo enseña aparte, como `NOT PAID`, y se termina así, sin volver a firmar:

```
uv run python 5-graph_agent_human_approval/show_checkpoints.py CLM-1317-3fa9c2d1 --finish
```

Ninguno llama a un modelo. Cada claim lleva un código distinto en cada lanzamiento, para que el agente no vea lo que respondió la vez anterior. En LangSmith es el campo `thread_id` de la respuesta.

### Comprobar que aguanta

Las notas no dicen si el agente se para cuando debe o si sobrevive a un corte. Eso lo mira esta prueba, con respuestas inventadas en lugar del modelo, así que es gratis:

```
uv run python 5-graph_agent_human_approval/check_durability.py
```

Comprueba que se para solo por encima de 1.000 $, que sigue donde estaba después de cortar el programa a la fuerza, que un pago cortado se puede terminar y que nunca paga dos veces. Todas las líneas tienen que poner `PASS`. Usa tu base de datos y al terminar borra lo que ha guardado.

### Si lo llevas a producción: una tabla propia para las ejecuciones

En `agent_evals` hay cinco tablas. `payments` es nuestra, y las otras cuatro (`checkpoints`, `checkpoint_blobs`, `checkpoint_writes` y `checkpoint_migrations`) las crea LangGraph. Los datos de un claim se relacionan por su `thread_id`, pero ninguna tabla tiene una sola fila por ejecución, y no hay claves foráneas. La base de datos no impediría, por ejemplo, un pago de una ejecución que no existe.

Para este repo es suficiente. En producción, crea una tabla propia, por ejemplo `claim_runs`, con una fila por ejecución, y haz que `payments` apunte a ella con una clave foránea:

```
claim_runs (thread_id, claim_id, status, created_at, decided_at, approved_at, approved_by, updated_at)
    ↑
payments (thread_id → claim_runs, amount, paid_at)
```

Así solo se puede pagar una ejecución que existe, y saber qué claims esperan una firma es una consulta sencilla a tu tabla, sin depender de cómo guarda LangGraph sus datos por dentro. No cambies las tablas de LangGraph: una actualización de la librería podría fallar.

**Guarda también las fechas en tu tabla.** En las de LangGraph cuesta encontrarlas: `checkpoints` la tiene dentro de un JSON, y `checkpoint_writes` y `checkpoint_blobs` no tienen ninguna.

| Columna | Para qué sirve |
| --- | --- |
| `created_at` | Cuándo entró el claim |
| `decided_at` | Cuándo decidió el agente |
| `approved_at` y `approved_by` | Cuándo se firmó y quién |
| `updated_at` | El último cambio |
| `paid_at` (en `payments`) | Cuándo se pagó |

Con ellas puedes responder a lo que importa al negocio: cuánto espera un cliente a que alguien firme, o qué claims llevan más de 24 horas parados. Dos consejos:

- **Usa `TIMESTAMPTZ`, no `TIMESTAMP`.** Guarda el instante exacto, sin líos entre la hora local y UTC.
- **Deja que la hora de creación la ponga la base de datos**, con `DEFAULT now()`, como ya hace `paid_at` en este repo.

Mientras tanto, esta consulta saca la fecha de cada punto de guardado. Se lanza en el SQL Editor de Supabase y solo lee:

```sql
SELECT thread_id,
       metadata->>'step' AS step,
       (checkpoint->>'ts')::timestamptz AS saved_at
FROM agent_evals.checkpoints
ORDER BY saved_at;
```

No la uses para saber cuándo se escribió algo en `checkpoint_writes`: esas filas cuelgan de un punto de guardado anterior. Una firma, por ejemplo, saldría con la hora en que empezó la espera.

**Decide cuánto tiempo guardas los datos.** LangGraph añade filas y no borra las antiguas. Es útil como historial, pero las tablas crecen con cada ejecución.

## Probar otros modelos

Los modelos están en la lista `MODELS` de `shared/settings.py`, cada uno con su nivel de razonamiento (cuánto «piensa» antes de responder). Un experimento lanzado normalmente usa **el primero de la lista**. Para probar otro, añádelo con el nombre que tiene en OpenRouter.

También puedes lanzar un experimento con todos los modelos de la lista, uno detrás de otro. Es lo que más gasta, porque lo repite entero para cada uno:

```
uv run python run_experiment_with_various_models.py 3-agent_calculator
```

Cuando termine, saca la tabla que los compara. Solo incluye los lanzamientos hechos con el valor de `TINY` que tengas puesto en ese momento, para no mezclar pruebas de 5 claims con lanzamientos de 25:

```
uv run python compare_experiments_from_langsmith.py --models
```

Esta tabla añade tres columnas: `speed` (segundos por claim), `format_errors` (respuestas con un formato inservible que hubo que volver a pedir) y `failed` (claims que se quedaron sin respuesta). También se guarda en un CSV, `models_table_<dataset>.csv`.

<details>
<summary>Lanzar una sola vez con un modelo que no es el primero</summary>

Indica el modelo y el nivel antes del comando. Tienen que estar en `MODELS`.

```
# PowerShell (se queda puesto hasta que cierres la terminal)
$env:MODEL="meta/muse-ember"; $env:REASONING_EFFORT="high"; uv run python 1-llm_call/run_langsmith.py

# bash
MODEL=meta/muse-ember REASONING_EFFORT=high uv run python 1-llm_call/run_langsmith.py
```

</details>

## Si algo falla

- **Error `429`**: OpenRouter limita las cuentas nuevas a 20 peticiones por minuto. El repo ya espera entre llamadas para no llegar; si aun así te pasa, baja `MAX_REQUESTS_PER_MINUTE` en `shared/settings.py`.
- **No se puede escribir el CSV**: ciérralo en Excel y repite el comando.
- **«No experiment starting with...»**: ese experimento no se ha lanzado todavía con ese dataset, o falta `--dataset` en el comando.

## Dónde está cada cosa

- **`data/`** contiene las reclamaciones, las pólizas y las respuestas del tramitador.
- **`experiments/`** contiene una carpeta por experimento y los comandos para comparar.
  - Cada carpeta tiene un `run_langsmith.py` corto, con solo lo que hace distinto a ese experimento. La 4 tiene además `memory.py`, que prepara la memoria, y `show_memory.py`, que la enseña. La 5 tiene `graph.py` (el grafo), `database.py` (la base de datos), `show_checkpoints.py` y `check_durability.py`.
  - `shared/` contiene lo que usan todos:
    - `settings.py`: los ajustes (modelos, repeticiones, número de claims y dataset por defecto). Es el que más vas a tocar.
    - `claims.py`: carga los claims del dataset elegido.
    - `prompts.py` y `tools.py`: las instrucciones y las herramientas de los agentes. `payout_calculator.py` tiene las reglas de la calculadora y el límite a partir del cual hace falta una firma.
    - `model.py` y `agent.py`: la llamada al modelo y la ejecución del agente en un claim. `structured_decision.py` le pide la decisión con un formato fijo (experimentos 1 y 5).
    - `scoring.py` y `reports.py`: las notas y lo que ves al terminar. `score_guide.py` explica cada nota.
    - `langsmith_run.py`: sube los claims, lanza el experimento y lo puntúa.

## Crear tu propio experimento

Copia la carpeta del experimento más parecido y cambia **una sola cosa**. Si cambias varias a la vez, no sabrás cuál causó la diferencia. El nombre que le pongas a la carpeta, sin espacios, será el del experimento en los comandos y en LangSmith.

Haz el cambio dentro de tu carpeta, no en `shared/`: lo que cambies ahí afecta a todos los experimentos. Si cambias algo que influye en las respuestas, como las instrucciones o una herramienta, vuelve a lanzarlos antes de compararlos.

Un buen orden de trabajo es empezar por lo más simple, añadir piezas con el modelo siempre fijo y dejar para el final la prueba con varios modelos.
