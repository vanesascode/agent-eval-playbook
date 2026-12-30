# Revisión de código: experimento 7, tramo A

**Qué se revisó:** los 4 ficheros nuevos de `experiments/7-graph_parallel_agents_human_approval/` (`git diff`): `claim_graph.py`, `dispatcher.py`, `database.py` y `check_batch.py`.
**Contra qué:** los 8 criterios de aceptación del encargo y las reglas globales de la usuaria. No se usó ningún plan ni la revisión crítica.

> Los números de línea son los del código **sin** los comentarios `REVIEW CLAUDE`. En la copia comentada están algo más abajo.

## 🚦 Resumen

```
🔴 HIGH: 1     🟠 MEDIUM: 2     🟡 LOW: 4     ·     Sospechas sin confirmar: 0
```

El reparto, la espera sin frenar a los demás, los 3 intentos y el pago único por lote funcionan. Lo más importante es el #1: un corte en un momento concreto deja claims sin pagar, o un lote que ya no se puede reanudar.

## 1️⃣ Hallazgos y cómo probarlos

### #1 · 🔴 HIGH · Un claim cortado entre dos guardados se da por terminado

**Qué pasa:** LangGraph guarda cada paso en dos escrituras, primero el resultado y luego el checkpoint. Si el corte cae entre las dos, `snapshot.next` está vacío aunque falten pasos, y `is_cut_short` contesta que no está a medias.

```
Corte justo después de…    Al reanudar ahora                          Debería
decide (approve 1.000 $)   "hecho", sin pagar y sin avisar            pagarse
aprobar la persona         "hecho", sin pagar y sin avisar            pagarse
agent                      run_batch se cae: KeyError 'decision'      seguir en decide
```

- 📍 **Dónde:** `experiments/7-graph_parallel_agents_human_approval/claim_graph.py:127`. Lo usan `claim_graph.py:139` y `dispatcher.py:140`.
- ⚠️ **Por qué importa:** incumple los criterios 4 y 5. En el caso `agent`, el lote se cae cada vez que se reanuda. El momento es corto (entre dos escrituras), pero se repite en cada paso de cada claim. También ocurre sin apagón: basta con que falle la conexión al guardar el checkpoint. En ese caso el reintento da el claim aprobado por bueno sin pagarlo, o falla con `KeyError` en el segundo intento.
- 🧪 **Cómo lo pruebas tú:** no se puede a mano, porque hay que cortar en un instante exacto.
- 🤖 **Prueba automática:** se reprodujo con una prueba temporal ya borrada. Para repetirla: con `InMemorySaver`, hacer que `put` lance un error en la llamada 3 (tras `agent`) o 4 (tras `decide`), y llamar después a `run_batch`. `check_batch.py` no lo detecta, porque solo corta dentro de `decide`.
- 🔧 **Arreglo propuesto:** `return bool(snapshot.tasks) and not is_waiting(snapshot)`. Probado en memoria: con ese cambio, todos los cortes simulados terminan bien y pagados.
- 🔧 **Estado:** arreglado · se mira `snapshot.tasks`. Prueba nueva: la conexión se corta al guardar los pasos `agent` y `decide`

### #2 · 🟠 MEDIUM · `review()` no comprueba que el claim esté esperando

**Qué pasa:** acepta una decisión sobre cualquier claim, aunque no espere a nadie.

```
Dana aprueba → el pago falla → Eva rechaza por fraude → se PAGA, a nombre de Dana, y no sale ningún error
thread_id mal escrito → el agente arranca sin claim → con el modelo real, gasta dinero
claim ya rechazado → Eva lo aprueba → no pasa nada y no se avisa
claim aún a medias → Dana aprueba → el claim avanza y vuelve a esperar: su aprobación se pierde sin avisar
```

- 📍 **Dónde:** `experiments/7-graph_parallel_agents_human_approval/claim_graph.py:144-147`
- ⚠️ **Por qué importa:** la persona cree que ha decidido y no es así. Afecta a los criterios 2 y 3.
- 🧪 **Cómo lo pruebas tú:** no se puede todavía, porque falta el programa para decidir.
- 🤖 **Prueba automática:** los cuatro casos se reprodujeron con una prueba temporal ya borrada. Para repetirla: en el apartado 5 de `check_batch.py`, tras el pago fallido, llamar a `review(graph, thread_id, False, "Eva", "fraud")` y mirar los pagos.
- 🔧 **Estado:** arreglado · `review()` rechaza la decisión si el claim no espera, está a medias o no existe. Pruebas nuevas para los tres casos

### #3 · 🟠 MEDIUM · Dos personas a la vez: pagado, pero apuntado como rechazado

**Qué pasa:** dos programas pueden leer el mismo claim en espera y reanudarlo a la vez, con decisiones contrarias.

```
Dana aprueba ┐
             ├─ a la vez → hay pago (Dana), pero el claim dice approved=False, reviewed_by=Eva
Eva rechaza  ┘
```

- 📍 **Dónde:** `experiments/7-graph_parallel_agents_human_approval/claim_graph.py:147`
- ⚠️ **Por qué importa:** el registro contradice al dinero. El arreglo del #2 no basta, porque las dos pueden pasar la comprobación a la vez.
- 🧪 **Cómo lo pruebas tú:** no se puede a mano de forma fiable, porque depende del instante.
- 🤖 **Prueba automática:** se reprodujo con una prueba temporal ya borrada: dos hilos obligados a leer el claim a la vez. Salió 1 vez de 40; sin forzar la coincidencia, 0 de 20. Con una base de datos remota los tiempos son otros y no se ha medido.
- 🔧 **Arreglo propuesto:** una tabla de decisiones con `thread_id` como clave y `ON CONFLICT DO NOTHING`, igual que `pay_once`. Se reanuda siempre con la decisión guardada.
- 🔧 **Estado:** arreglado · tabla `reviews`: solo entra la primera decisión, y `review()` devuelve la que vale. La prueba guarda antes la decisión de la otra persona, para que el resultado no dependa de la suerte

### #4 · 🟡 LOW · Se puede rechazar sin motivo y decidir sin nombre

**Qué pasa:** `reason` vale `""` si no se pasa, y un nombre vacío también se acepta.

- 📍 **Dónde:** `experiments/7-graph_parallel_agents_human_approval/claim_graph.py:144`
- ⚠️ **Por qué importa:** el criterio 3 pide guardar quién y, si rechaza, el motivo.
- 🧪 **Cómo lo pruebas tú:** no se puede todavía, porque falta el programa para decidir.
- 🤖 **Prueba automática:** se reprodujo con una prueba temporal ya borrada: `review(graph, thread_id, False, "")` termina sin error y guarda los dos vacíos.
- 🔧 **Estado:** arreglado · el nombre es obligatorio, y el motivo también si se rechaza

### #5 · 🟡 LOW · No se comprueba que los claims recibidos sean los del lote

**Qué pasa:** `run_batch` confía en la lista que recibe. Si trae 2 claims de un lote de 5, trabaja 2 y no dice nada de los otros 3. Si el lote no existe, todos los claims «fallan» con `KeyError: 'CLM-1201'`.

- 📍 **Dónde:** `experiments/7-graph_parallel_agents_human_approval/dispatcher.py:151-160`
- ⚠️ **Por qué importa:** cambiar `TINY` antes de reanudar dejaría el lote incompleto sin avisar. Es LOW porque el lanzador aún no existe y podría evitarlo.
- 🧪 **Cómo lo pruebas tú:** no se puede todavía, porque falta el lanzador.
- 🤖 **Prueba automática:** se reprodujo con una prueba temporal ya borrada: `run_batch` con `CLAIMS[:2]` en un lote de 5, y con un lote inventado.
- 🔧 **Estado:** arreglado · `run_batch` se para si los claims no son los del lote

### #6 · 🟡 LOW · Al reanudar, `was_cut_short` y los tiempos no son fiables

**Qué pasa:** `was_cut_short` sale `True` al relanzar un lote que ya había terminado. Además, las respuestas de los claims hechos antes no llevan `attempts`, `seconds` ni `seconds_per_run`.

- 📍 **Dónde:** `experiments/7-graph_parallel_agents_human_approval/dispatcher.py:163-165` y `dispatcher.py:134-142`
- ⚠️ **Por qué importa:** en un lote reanudado, `run_scores` omite las notas de tiempo sin avisar (`experiments/shared/scoring.py:182`) y `timeline_rows` se cae con `KeyError: 'attempts'` (`experiments/shared/reports.py:36`). Conviene decidirlo antes de escribir el lanzador.
- 🧪 **Cómo lo pruebas tú:** no se puede todavía, porque falta el lanzador.
- 🤖 **Prueba automática:** la marca y el `KeyError` se reprodujeron con una prueba temporal ya borrada (`timeline_rows` con las respuestas de un lote relanzado). La omisión de las notas se vio leyendo el código.
- 🔧 **Estado:** arreglado · la marca se llama `continued` (el lote ya estaba empezado) y, en ese caso, las respuestas van sin tiempos. Falta que el lanzador lo avise (tramo B)

### #7 · 🟡 LOW · La protección contra el doble pago es por lote, no por claim

**Qué pasa:** la clave del pago incluye el lote. Si tras un corte se lanza un lote nuevo en vez de reanudar, el mismo claim se paga otra vez.

- 📍 **Dónde:** `experiments/7-graph_parallel_agents_human_approval/database.py:103-108` (y `database.py:83`)
- ⚠️ **Por qué importa:** repetir experimentos lo necesita, así que puede ser a propósito. Pero el criterio 6 dice «nunca», y ese límite no está escrito. Lo decide la usuaria.
- 🧪 **Cómo lo pruebas tú:** no se puede todavía, porque falta el lanzador.
- 🤖 **Prueba automática:** se reprodujo con una prueba temporal ya borrada: dos lotes con los mismos claims dejan dos pagos de `CLM-1202`.
- 🔧 **Estado:** descartado por la usuaria · hace falta para poder repetir experimentos. Queda explicado en `pay_once`

## 2️⃣ Confianza

- ✅ **Verificados:** #1 a #7, ejecutando el código real con `InMemorySaver` y las funciones de la base de datos sustituidas por otras en memoria. En el #6, la parte de las notas solo se leyó.
- ❓ **Sospechas sin confirmar:** ninguna. Falta ver el #1 y el #3 en Postgres. La causa del #1 está en LangGraph (`get_state`), no en dónde se guarda.
- 🗑️ **Descartado:**
    - Que la espera de un claim pare el repartidor: no pasa, y cada claim guarda en su propio hilo.
    - Que un pago se repita en el mismo lote si falla el guardado posterior: no pasa.
    - Que un solo `PostgresSaver` haga cola: se crea uno por claim, y su cerrojo es de cada objeto.
    - Inyección SQL: los datos van como parámetros, y `SCHEMA` es una constante.
    - Mezcla con el experimento 5: usa otro esquema.
    - Código copiado de los experimentos 5 y 6: es a propósito.

### Criterios de aceptación

| Criterio | Resultado |
|---|---|
| 1. Varios a la vez, un hilo por claim | Cumple en memoria |
| 2. Espera sin frenar a los demás | Cumple en memoria, con #2 |
| 3. Aprobar o rechazar, con quién y motivo | En parte: #2, #3 y #4 |
| 4. Reintento desde el último paso | En parte: #1 |
| 5. Terminar un lote cortado | En parte: #1, #5 y #6 |
| 6. Nunca se paga dos veces | Cumple dentro de un lote: #7 |
| 7. Datos separados del experimento 5 | Cumple, visto en el código |
| 8. Prueba gratuita | Existe y no llama al modelo. No cubre #1, #2 ni #3 |

## 3️⃣ No revisado

- `check_batch.py` contra Postgres: no se permitía conectarse. No se ejecutaron las consultas SQL, el límite de 10 conexiones ni el borrado final.
- El corte real con `os._exit` en otro proceso: en memoria se imitó con una excepción.
- El modelo real, LangSmith y lo que llega en el siguiente tramo.

Ficheros abiertos: los 4 de `experiments/7-graph_parallel_agents_human_approval/`; `graph.py`, `database.py`, `run_langsmith.py` y `check_durability.py` (principio) de `experiments/5-graph_agent_human_approval/`; `graph.py` y `run_langsmith.py` de `experiments/6-graph_parallel_agents/`; `agent.py`, `claims.py`, `settings.py`, `model.py`, `structured_decision.py`, `scoring.py`, `langsmith_run.py`, `reports.py`, `score_guide.py`, `tools.py` y `payout_calculator.py` de `experiments/shared/` (varios solo en parte); `pyproject.toml`; `.env.example`; el principio de `data/knowledge.json` y `data/plans.json`; de la skill `review-and-qa`: `SKILL.md`, `references/code-review.md`, `references/analysis-checklist.md`, `references/scope-and-quality-bar.md`, `references/comment-format.md`, `assets/review-comment.template.md` y `assets/summary-report.template.md`; de las librerías instaladas (en parte): `langgraph/pregel/main.py`, `langgraph/pregel/_loop.py`, `langgraph/_internal/_retry.py`, `langgraph/checkpoint/postgres/__init__.py`, `langgraph/checkpoint/postgres/base.py` y `psycopg/cursor.py`.
