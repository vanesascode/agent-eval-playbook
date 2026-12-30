# agent-eval-playbook

[English](README.md) | Español

Cuando construyes un agente de IA, probarlo un par de veces a mano no te dice si funciona bien, ni si el último cambio lo ha mejorado. Para saberlo hace falta una evaluación (un *eval*): le das al agente una lista fija de casos con la respuesta correcta ya conocida, y mides cuántos acierta.

Este repo es un ejemplo completo de cómo hacerlo. El caso es una aseguradora de viajes: el agente lee una reclamación (un *claim*) y decide si la aprueba (`approve`), la rechaza (`decline`) o la pasa a una persona (`refer`). Si la aprueba, también calcula cuánto hay que pagar. Después comparamos su respuesta con la que dio un tramitador humano.

![Recorrido por el repo: leer la guía, lanzar un experimento, ver los gráficos, abrir los pasos en LangSmith y comparar dos lanzamientos](docs/images/demo.gif)

## Los experimentos

Hay siete versiones del agente. Cada una añade una sola cosa a otra más sencilla, y así se puede ver qué aporta cada pieza.

| Carpeta | Qué prueba |
| --- | --- |
| `1-llm_call` | Una sola pregunta al modelo, sin agente ni herramientas |
| `2-agent_basic` | Un agente con una herramienta para registrar su decisión |
| `3-agent_calculator` | El anterior, más una calculadora de pagos |
| `4-agent_calculator_rag` | El anterior, más una memoria donde buscar datos (RAG) |
| `5-graph_agent_human_approval` | El 3, sin la memoria, hecho con LangGraph: guarda cada paso y se para si hace falta una firma |
| `6-graph_parallel_agents` | El 3, trabajando varios claims a la vez |
| `7-graph_parallel_agents_human_approval` | El 5, trabajando varios claims a la vez: los que necesitan una firma esperan sin frenar a los demás |

**El nombre de la carpeta es el nombre del experimento.** Es el que usas en todos los comandos, y también el que aparece en LangSmith.

La primera palabra del nombre dice cómo está construido:

- **`llm`**: una llamada al modelo.
- **`agent`**: un agente ya hecho, con `create_agent` de LangChain. Le damos el modelo, las herramientas y las instrucciones, y él se organiza.
- **`graph`**: los pasos los definimos nosotros, con LangGraph, en un fichero `graph.py` (en el 7 hay dos: `claim_graph.py` y `dispatcher.py`).

`create_agent` también crea por dentro un grafo de LangGraph (el modelo y las herramientas, en bucle). La diferencia es quién lo define.

Los cuatro últimos tienen su propia guía, dentro de su carpeta: [4: la memoria](experiments/4-agent_calculator_rag/README_ES.md), [5: la firma de una persona](experiments/5-graph_agent_human_approval/README_ES.md), [6: varios agentes a la vez](experiments/6-graph_parallel_agents/README_ES.md) y [7: las dos cosas juntas](experiments/7-graph_parallel_agents_human_approval/README_ES.md).

## Comandos principales

Un resumen para tenerlos a mano. Se lanzan desde la carpeta `experiments`, y más abajo se explica cada uno con detalle. Si es tu primera vez, empieza por [preparar el repo](#preparar-el-repo).

**De pago, porque llaman al modelo:**

```
# Lanzar un experimento (cambia la carpeta por la que quieras)
uv run python 3-agent_calculator/run_langsmith.py

# Lanzar un experimento con todos los modelos de la lista MODELS
uv run python run_experiment_with_various_models.py 3-agent_calculator
```

**Gratis, porque solo leen de LangSmith:**

```
# Ver qué lanzamientos tienes guardados, y sus nombres
uv run python list_runs_from_langsmith.py

# Comparar las notas de dos o más experimentos
uv run python compare_experiments_from_langsmith.py 2-agent_basic 3-agent_calculator

# Comparar todos los modelos que has probado
uv run python compare_experiments_from_langsmith.py --models

# Guardar en un CSV por qué decidió cada cosa
uv run python export_rationales_from_langsmith.py 3-agent_calculator
```

Todos usan los claims de `DEFAULT_DATASET`, menos `list_runs_from_langsmith.py`, que enseña los de los dos datasets. Para usar otros, añade `--dataset even-harder` al final.

Con más detalle: [lanzar](#tu-primera-evaluación), [elegir los claims](#elegir-los-claims), [comparar](#comparar-experimentos), [leer por qué decidió](#leer-por-qué-decidió-cada-cosa) y [probar modelos](#probar-otros-modelos). Los experimentos 4, 5, 6 y 7 tienen además comandos propios, en la guía de su carpeta.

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

También se abre una pestaña en el navegador con la **matriz de confusión**, que enseña qué tipo de fallos hubo. Este es un ejemplo con números inventados:

![Ejemplo de matriz de confusión: las decisiones del tramitador en las filas y las del agente en las columnas](docs/images/confusion_matrix.png)

Cada fila es lo que decidió el tramitador, y cada columna, lo que decidió el agente. En la diagonal, de arriba a la izquierda a abajo a la derecha, están los claims en los que coinciden. Los demás son fallos: aquí, por ejemplo, el agente aprobó un claim que el tramitador había rechazado (segunda fila, primera columna).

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

Cada experimento recibe una letra, para que las tablas no sean tan anchas. Las notas salen en tres tablas: si decide bien, qué cuestan sus errores, y qué cuesta y cuánto tarda. Esta es una versión recortada, con números inventados:

```
A = 2-agent_basic-openai-gpt-6-luna-none-5d0c1b7e
B = 3-agent_calculator-openai-gpt-6-luna-none-b0b83a5a

Does it decide well?

         accuracy  decision_accuracy
A            0.60               0.80
B            0.88               0.92
perfect      1.00               1.00

What do its mistakes cost, and how much work does it leave to people?

         cost_of_mistakes
A                  2100.0
B                   350.0
perfect               0.0

What does it cost, and how long does it take?

   llm_cost  seconds_per_claim
A     0.020               3.10
B     0.025               3.80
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

Si quieres otro, tienes que escribir más parte de su nombre. Para ver todos los resultados guardados, de los dos datasets, lanza este comando:

```
uv run python list_runs_from_langsmith.py
```

Enseña cuándo se lanzó cada uno, cuántos claims usó y su nombre completo. Solo lee, así que es gratis.

Imagina que te salen estos tres:

```
Runs with the dataset harder (3)
  LAUNCHED          CLAIMS     NAME
  2026-01-14 10:20  25 claims  3-agent_calculator-meta-muse-ember-high-3fa90c18
  2026-01-13 17:05  25 claims  3-agent_calculator-openai-gpt-6-luna-none-71c2e9d4
  2026-01-12 09:30  25 claims  3-agent_calculator-openai-gpt-6-luna-none-b0b83a5a
```

El nombre lleva el experimento, el modelo (`openai-gpt-6-luna`), su nivel de razonamiento (`none`) y un código aleatorio que lo hace único. Esos días son un lunes (el 12), un martes y un miércoles. Según lo que escribas, se usa uno u otro:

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
- **`cost_of_mistakes`**: cuánto dinero costarían sus errores. No todos pesan igual: rechazar por error cuenta 1.500 \$, y pasar un caso a una persona sin necesidad, 50 \$.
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
| `seconds_per_claim` | ¿Cuánto tarda un claim, de media? |
| `slowest_claim` | ¿Cuánto tarda el claim más lento? |
| `seconds_per_run` | ¿Cuánto tarda el lote entero, contando también los claims que fallan? Solo en los experimentos 6 y 7, que trabajan varios a la vez. |
| `replies_429` | ¿Cuántas veces respondió OpenRouter «demasiadas peticiones», en los claims que al final se respondieron? |
| `retried_claims` | ¿Cuántos claims fallaron y hubo que volver a intentar, y al final se respondieron? Solo en los experimentos 6 y 7. |

### Qué nota es buena

| Nota | De… a… | Mejor | Por qué |
| --- | --- | --- | --- |
| `accuracy` | 0 a 1 | Alta | Cada acierto es un claim que nadie tiene que corregir. |
| `decision_accuracy` | 0 a 1 | Alta | Nunca es menor que `accuracy`. Si es mucho mayor, el agente decide bien pero calcula mal los importes. |
| `precision` | 0 a 1 | Alta | Si es baja, paga claims que no debería. |
| `recall` | 0 a 1 | Alta | Si es baja, deja sin pagar a clientes con derecho. Mírala junto a `precision`: aprobarlo todo da un `recall` de 1. |
| `kappa` | -1 a 1 | Alta | 1 es perfecto, 0 es como el azar y por debajo de 0 es peor que el azar. |
| `cost_of_mistakes` | 0 \$ en adelante | Baja | Es dinero perdido. |
| `unsupervised_mistakes` | 0 \$ hasta `cost_of_mistakes` | Baja | Se paga antes de que alguien pueda pararlo. |
| `needs_approval` | 0 a 1 | Cerca del agente perfecto | Más alta es más trabajo para las personas; más baja puede ser que no aprobó claims que debía. |
| `straight_through` | 0 a 1 | Cerca del agente perfecto | Más baja, pasa trabajo que podía hacer. Más alta, decide claims que debía pasar a una persona. |
| `found_fact` | 0 a 1 | Alta | Sin el dato, el agente solo puede adivinar. |
| `llm_cost` | 0 \$ en adelante | Baja | Solo entre agentes que aciertan parecido: uno barato que se equivoca sale caro. [Cuidado con la caché](#cuidado-con-el-coste-el-segundo-lanzamiento-puede-salir-más-barato). |
| `seconds_per_claim` | 0 en adelante | Baja | El cliente espera menos. Trabajar varios claims a la vez no la baja. |
| `slowest_claim` | 0 en adelante | Baja | Un lote nunca puede tardar menos que esto. |
| `seconds_per_run` | `slowest_claim` en adelante | Baja | Es lo que baja al trabajar varios claims a la vez. |
| `replies_429` | 0 en adelante | Baja | Cada una es una llamada que hubo que repetir. Muchas indican demasiados agentes a la vez. |
| `retried_claims` | 0 en adelante | Baja | Las llamadas del intento fallido se pagan, y `llm_cost` no las incluye. |

Si activas el límite de peticiones por minuto (`MAX_REQUESTS_PER_MINUTE`), los tiempos no incluyen esa espera, salvo `seconds_per_run`.

`cost_of_mistakes`, `unsupervised_mistakes`, `llm_cost`, `seconds_per_run`, `replies_429` y `retried_claims` son del lanzamiento entero: compara solo lanzamientos con el mismo número de claims.

Ninguna nota cuenta los claims que fallaron del todo, salvo `seconds_per_run`. Por eso, un 0 en `replies_429` o en `retried_claims` no significa que todo fuera bien: mira también si la terminal avisa de claims fallidos.

**El agente perfecto** es el que acertaría todo. Sirve de meta para las dos notas en las que lo ideal no es ni el máximo ni el mínimo. Con los 25 claims sacaría:

| Dataset | `needs_approval` | `straight_through` |
| --- | --- | --- |
| `harder` | 0.48 | 0.76 |
| `even-harder` | 0.20 | 0.92 |

No hace falta que te lo aprendas: al comparar, sale en la fila `perfect`, y debajo de las tablas se explica cada nota.

### Cuidado con el coste: el segundo lanzamiento puede salir más barato

**Si lanzas dos experimentos seguidos, el segundo puede costar bastante menos sin ser mejor.** Se debe al *prompt caching*.

**Qué es el *prompt caching*.** El *prompt* es todo el texto que le enviamos al modelo en cada llamada. Aquí lleva las instrucciones, el texto de la póliza y el claim. Las instrucciones y la póliza son iguales en todas las llamadas; solo cambia el claim, que va al final:

```
Llamada 1:  [ instrucciones + póliza ]  [ claim 1 ]
Llamada 2:  [ instrucciones + póliza ]  [ claim 2 ]
              ↑ igual que antes            ↑ nuevo
```

El modelo tiene que procesar todo ese texto antes de responder, y eso se paga. Para no repetir trabajo, el proveedor guarda un rato la parte del principio que ya ha procesado: es la **caché**. Si la siguiente llamada empieza por el mismo texto, lo reutiliza y **cobra esa parte mucho más barata**. Es como un profesor que ya se ha leído el libro: para la segunda pregunta solo tiene que leer la pregunta.

**Solo se guarda el texto que enviamos, no las respuestas.** El modelo piensa cada claim de nuevo, así que la caché cambia el precio, pero no copia las decisiones. En este repo no hay que activarla: el proveedor lo hace solo.

**Por qué engaña al comparar.** El primer lanzamiento llena la caché, y el segundo se la encuentra llena. Nos pasó con el experimento 6: el mismo agente, el mismo modelo y los mismos 25 claims, lanzados con cinco minutos de diferencia:

| | Primero | Segundo |
| --- | --- | --- |
| Llamadas al modelo | 64 | 64 |
| Parte del texto enviado que ya estaba en la caché | 81 % | 95 % |
| `llm_cost` | 0.0119 | 0.0078 |

El segundo costó un 34 % menos haciendo el mismo trabajo. El primero también aprovechó la caché, porque sus 64 llamadas comparten el principio, pero tuvo que llenarla.

**Qué hacer para que no te engañe:**

- **No elijas un agente por una diferencia pequeña de coste.** Puede deberse solo al orden en que los lanzaste.
- **Para compararlos en igualdad,** lanza cada uno dos veces seguidas y compara los segundos lanzamientos. O deja pasar un buen rato entre uno y otro, para que la caché se borre: con este modelo dura unos 30 minutos, pero depende del proveedor.
- **Para verlo en LangSmith,** abre una llamada al modelo y mira cuántos de sus tokens de entrada (los trozos en que se mide el texto) son `cache_read`: son los que salieron de la caché.

### Los pagos de más de 1.000 \$ necesitan una firma

En una aseguradora real, un agente no debería pagar mucho dinero sin que nadie lo mire. Por eso todos los experimentos siguen la misma regla: si el agente aprueba más de 1.000 \$, una persona tiene que firmarlo antes de pagar. No es lo mismo que `refer`:

| Qué pasa | Qué se hace | Quién lo elige |
| --- | --- | --- |
| El agente lo tiene claro y son 1.000 \$ o menos | Se paga | El agente |
| El agente lo tiene claro, pero son más de 1.000 \$ | Una persona revisa y firma | El código, siempre |
| El agente no sabe qué hacer (`refer`) | Una persona lo decide | El agente |
| El seguro no lo cubre (`decline`) | Se rechaza | El agente |

La regla la aplica el código y no el modelo, que podría olvidarla. Solo los experimentos 5 y 7 se paran de verdad y esperan a alguien. En los demás no hay nadie firmando: solo marcan qué claims lo necesitarían. La respuesta del agente sigue siendo `approve` con su importe, así que las demás notas no cambian.

De ahí salen dos notas que conviene leer juntas. **`unsupervised_mistakes`** es la parte de `cost_of_mistakes` que nadie vería a tiempo: los pagos equivocados de 1.000 \$ o menos. **`needs_approval`** es el trabajo que cuesta esa seguridad. Por ejemplo, con estos errores:

| Error del agente | `cost_of_mistakes` | `unsupervised_mistakes` |
| --- | --- | --- |
| Paga 1.836 \$ en vez de 1.336 \$ | 500 \$ | 0 \$, lo ve quien firma |
| Paga 400 \$ y había que rechazar | 400 \$ | 400 \$, no lo ve nadie |
| Usa `refer` en un caso que estaba claro | 50 \$ | 0 \$, no se paga nada |

Suponemos que quien firma se da cuenta del error, y en la vida real no siempre pasa. El límite es `APPROVAL_LIMIT`, en `shared/payout_calculator.py`.

### Apuntar una nota a mano: `create_feedback`

Las notas de las tablas anteriores se ponen solas. Al lanzar un experimento, el programa compara cada respuesta del agente con la del tramitador y guarda el resultado en LangSmith. No tienes que hacer nada.

Pero hay cosas que ningún programa puede saber en ese momento, porque dependen de una persona o pasan más tarde. Por ejemplo:

- **Si el cliente quedó contento:** el 👍 o 👎 que da a una respuesta.
- **Si la persona que revisa un pago está de acuerdo con el agente:** lo aprueba o lo rechaza.
- **Si la decisión resultó ser mala:** semanas después, un cliente reclama y tenía razón.

Para eso está `create_feedback`: añade una nota a una respuesta del agente que ya está guardada en LangSmith. Es como volver a un examen ya corregido y escribir algo en el margen.

**En este repo lo usa el experimento 7.** Cuando Dana rechaza un pago porque falta el recibo, se guarda así:

```python
from langsmith import Client

Client().create_feedback(
    run_id,                           # a qué respuesta del agente le pones la nota
    key="person_approved",            # el nombre de la nota
    score=0,                          # 1 = lo aprobó, 0 = lo rechazó
    comment="Dana: falta el recibo",  # el motivo
    session_id=project_id,            # el experimento de LangSmith donde está esa respuesta
)
```

Después, en LangSmith, verás `person_approved` junto a las demás notas de ese claim. `run_id` y `project_id` son los identificadores que LangSmith da a cada respuesta y a cada experimento. El experimento 7 los guarda en su base de datos, así que no tienes que buscarlos.

### Cuántas veces lanzarlo

El mismo modelo puede responder distinto cada vez, así que no te fíes de una sola ejecución ni de 5 claims. Para sacar conclusiones, usa `TINY = False` y `N_TIMES = 3`.

## Leer por qué decidió cada cosa

Las notas dicen cuánto falla el agente, pero no por qué. Para eso, este comando crea un CSV con la decisión del tramitador, la del agente y la explicación que dio cada uno:

```
uv run python export_rationales_from_langsmith.py 3-agent_calculator
```

Los nombres funcionan igual que al comparar, y también puedes poner varios para verlos lado a lado. El fichero se guarda en `experiments/` y su nombre empieza por `rationales_`.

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

Esta tabla añade tres columnas: `at_once` (cuántos claims se trabajaban a la vez: 1, salvo en los experimentos 6 y 7), `format_errors` (respuestas con un formato inservible que hubo que volver a pedir) y `failed` (claims que se quedaron sin respuesta). También se guarda en un CSV, `models_table_<dataset>.csv`.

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

- **Error `429`**: OpenRouter está recibiendo demasiadas peticiones tuyas. Puede pasar con una cuenta nueva. Pon `MAX_REQUESTS_PER_MINUTE = 18` en `shared/settings.py`: el repo esperará entre llamadas para no pasar de ese número. Si aun así te ocurre, bájalo. En los experimentos 6 y 7, prueba antes a bajar `MAX_CONCURRENCY`.
- **No se puede escribir el CSV**: ciérralo en Excel y repite el comando.
- **«No experiment starting with...»**: ese experimento no se ha lanzado todavía con ese dataset, o falta `--dataset` en el comando.

## Dónde está cada cosa

- **`data/`** contiene las reclamaciones, las pólizas y las respuestas del tramitador.
- **`experiments/`** contiene una carpeta por experimento y los comandos para comparar.
  - Cada carpeta tiene un `run_langsmith.py` corto, con solo lo que hace distinto a ese experimento. La 4 tiene además `memory.py`, que prepara la memoria, y `show_memory.py`, que la enseña. La 5 tiene `graph.py` (el grafo), `database.py` (la base de datos), `show_checkpoints.py` y `check_durability.py`. La 6 tiene su propio `graph.py`, y `check_parallel.py`, que lo prueba gratis. La 7 tiene `claim_graph.py` (el grafo de un claim), `dispatcher.py` (el que los reparte), `database.py`, `review_claims.py` (para aprobar o rechazar), `langsmith_notes.py` (que apunta esas decisiones en LangSmith) y `check_batch.py`, que lo prueba sin llamar al modelo.
  - `shared/` contiene lo que usan todos:
    - `settings.py`: los ajustes (modelos, repeticiones, número de claims y dataset por defecto). Es el que más vas a tocar.
    - `claims.py`: carga los claims del dataset elegido.
    - `prompts.py` y `tools.py`: las instrucciones y las herramientas de los agentes. `payout_calculator.py` tiene las reglas de la calculadora y el límite a partir del cual hace falta una firma.
    - `model.py` y `agent.py`: la llamada al modelo y la ejecución del agente en un claim. `structured_decision.py` le pide la decisión con un formato fijo (experimentos 1, 5 y 7).
    - `scoring.py` y `reports.py`: las notas y lo que ves al terminar. `score_guide.py` explica cada nota.
    - `colors.py`: los colores de la terminal. Si no los quieres, pon `NO_COLOR=1`.
    - `langsmith_run.py`: sube los claims, lanza el experimento y lo puntúa.

## Crear tu propio experimento

Copia la carpeta del experimento más parecido y cambia **una sola cosa**. Si cambias varias a la vez, no sabrás cuál causó la diferencia. El nombre que le pongas a la carpeta, sin espacios, será el del experimento en los comandos y en LangSmith.

Haz el cambio dentro de tu carpeta, no en `shared/`: lo que cambies ahí afecta a todos los experimentos. Si cambias algo que influye en las respuestas, como las instrucciones o una herramienta, vuelve a lanzarlos antes de compararlos.

Un buen orden de trabajo es empezar por lo más simple, añadir piezas con el modelo siempre fijo y dejar para el final la prueba con varios modelos.

## De dónde sale este repo

He hecho este repo mientras cursaba [The complete roadmap to FDE and AI Architect with Agent Harness Engineering, LangGraph, ADLC, MCP, AWS AgentCore, Evals](https://www.udemy.com/course/ai-fde-forward-deployed-engineer-agentic-ai-architect/), de Ed Donner. La idea original y los ejercicios de los que parte son suyos.

**Los datos también son suyos.** Los claims, las pólizas, las decisiones del tramitador, los planes, el texto de la póliza y los datos de la memoria vienen del curso. Solo he hecho cambios pequeños, como quitar el nombre de la aseguradora. Son inventados: no hay clientes reales.

**Lo que he hecho por mi cuenta:**

- **De notebooks a ficheros de Python.** El curso usa mucho los notebooks de Jupyter, que van muy bien para aprender paso a paso. Yo prefiero pasar los ejercicios a ficheros `.py`, para acostumbrarme a lo que vería en producción: código repartido en módulos, que se lanza desde la terminal y se revisa bien en Git.
- **Mi propia selección de experimentos.** No he copiado el curso entero. He elegido los experimentos que me interesaban, los he modificado a mi gusto y he añadido variantes.
- **Un playbook para reutilizar.** Los experimentos comparten el código que carga los claims, llama al modelo, puntúa y compara. Así se puede cambiar el modelo, los claims o el número de repeticiones sin tocar los experimentos, lanzar uno con varios modelos en un solo comando y ver los resultados juntos en una tabla.
