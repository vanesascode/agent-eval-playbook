# Revisión de código: experimento 7, varios agentes a la vez con aprobación humana

**Qué se revisó:** el `git diff` completo sin commit de la rama `parallel-human-approval`: la carpeta `experiments/7-graph_parallel_agents_human_approval/`, los cambios en `experiments/shared/`, `compare_experiments_from_langsmith.py` y los README.
**Contra qué:** los 11 criterios de aceptación del encargo y las reglas globales de la usuaria. En el repo no hay spec, constitución ni guía raíz.

> Las líneas son las del código original, sin contar los comentarios `REVIEW CLAUDE` añadidos en la copia. Las rutas sin carpeta son de `experiments/7-graph_parallel_agents_human_approval/`.

## 🚦 Resumen

```
🔴 HIGH: 0     🟠 MEDIUM: 4     🟡 LOW: 2     ·     Sospechas sin confirmar: 0
```

Lo más delicado, el dinero, aguanta: no se consiguió pagar dos veces, ni pagar algo rechazado, ni perder la primera decisión.

## 1️⃣ Hallazgos y cómo probarlos

### #1 · 🟠 MEDIUM · `--resume` puede terminar el lote con otro modelo, sin avisar

**Qué pasa:** el lote no guarda con qué modelo se lanzó. Al reanudarlo se usa el que haya en ese momento.

```
lanzas con high → se corta → copias el comando que sale en pantalla → sigue con none
LangSmith: todo el lote aparece como «none», aunque parte lo hizo «high»
```

- 📍 **Dónde:** `run_langsmith.py:70-72`. El lote se guarda en `database.py:33-42` (tabla `batch_claims`).
- ⚠️ **Por qué importa:** la comparación de modelos sale mal y nada lo indica. Con `run_experiment_with_various_models.py` ocurre siempre que se reanuda un modelo que no es el primero de la lista, porque el comando impreso no lleva el modelo. El README solo pide repetir `--dataset` y `TINY`.
- 🧪 **Cómo lo pruebas tú:** no se puede a mano sin gastar, porque hay que lanzar un lote real.
- 🤖 **Prueba automática:** se reprodujo en memoria, ya borrada. Para repetirla: llamar a `work_batch` con `MODEL=openai/gpt-6-luna REASONING_EFFORT=high` y mirar el comando que imprime; después, reanudar sin esas variables y mirar `experiment_name`, que termina en `none`.
- 🔧 **Estado:** arreglado (2026-12-29): el lote guarda su modelo, y no se puede reanudar con otro (`why_not_resume`). Prueba: sección 8 de `check_batch.py`.

### #2 · 🟠 MEDIUM · Hay decisiones que nunca llegan a LangSmith

**Qué pasa:** la nota `person_approved` solo se intenta poner una vez, justo al decidir. En estos casos se pierde:

```
a) decides antes de que el lote se puntúe → luego --resume lo puntúa → la nota no se pone
b) reanudas un lote ya puntuado y con decisiones → la fila nueva sale sin ellas
c) firma → corte → --finish paga → la nota no se pone, y no avisa
```

- 📍 **Dónde:** `review_claims.py:70-80` y `review_claims.py:95-101` (`finish`); `run_langsmith.py:103`.
- ⚠️ **Por qué importa:** no se cumple el criterio 9. La media de `person_approved` sale con menos casos de los reales, y es la que el README propone para decidir si subir el límite de 1.000 $.
- 📎 **Relacionado:** `save_langsmith_rows` va después de todo el informe. Si falla algo antes, como abrir el gráfico, el lote queda sin enlazar aunque esté puntuado (visto leyendo, no ejecutado).
- 🧪 **Cómo lo pruebas tú:** en un lote cortado, aprueba un claim que espere, reanuda el lote y busca ese claim en LangSmith. Reanudar cuesta dinero si faltan claims.

    ➜ Si falla ves: el claim sin `person_approved`. Si está bien ves: la nota con el nombre.
- 🤖 **Prueba automática:** a) y c) se reprodujeron con un cliente de LangSmith falso, en una prueba ya borrada: 0 notas enviadas en los dos casos. b) se deduce del mismo código.
- 🔧 **Estado:** arreglado (2026-12-29): la base de datos recuerda qué decisiones están ya en LangSmith, y las que faltan se envían al puntuar, al decidir, con `--finish` o con `--send` (`langsmith_notes.py`). Prueba: sección 10.

### #3 · 🟠 MEDIUM · Se puede reanudar un lote que todavía está en marcha

**Qué pasa:** nada comprueba si otro programa ya trabaja ese lote, y `review_claims.py` anima a hacerlo.

```
ventana 1: lote en marcha
ventana 2: review_claims.py <lote> → «the program was cut short… --resume» (no es verdad)
           --resume → los dos programas trabajan los mismos claims
```

- 📍 **Dónde:** `dispatcher.py:156` (`run_batch`) y los mensajes de `review_claims.py:62-67`.
- ⚠️ **Por qué importa:** se paga el modelo dos veces. Además, si los dos programas deciden distinto, queda un claim pagado cuyo estado guardado dice que se rechazó.
- 🧪 **Cómo lo pruebas tú:** con un lote en marcha, lanza `review_claims.py <lote>` en otra ventana (es gratis). No lances el `--resume`.

    ➜ Si falla ves: claims en `Without a decision` y el consejo de reanudar. Si está bien ves: que el lote sigue en marcha.
- 🤖 **Prueba automática:** se reprodujo con dos hilos y modelos inventados, en una prueba ya borrada: 10 llamadas al agente para 5 claims, y un claim con pago de 500 $ y estado `decline`.
- 🔧 **Estado:** arreglado (2026-12-29): cerrojo de Postgres mientras se trabaja un lote (`only_one_program`). Se suelta solo si el programa se corta. `review_claims.py` dice que sigue en marcha. Prueba: sección 8.

### #4 · 🟠 MEDIUM · Hay fallos que no se reintentan, y uno que `--resume` nunca arregla

**Qué pasa:** `RetryPolicy` sin `retry_on` no repite todos los errores. LangGraph deja fuera `RuntimeError`, `ValueError` y `KeyError`, entre otros.

```
«no usable reply after 3 tries» (RuntimeError) → FAILED after 1 attempts
el modelo escribe mal la póliza (KeyError)     → FAILED after 1 attempts → --resume → vuelve a fallar igual
```

- 📍 **Dónde:** `dispatcher.py:31`; la herramienta, en `claim_graph.py:101`.
- ⚠️ **Por qué importa:** no se cumple el criterio 4. En el segundo caso el claim queda atascado: la petición equivocada ya está guardada y se repite tal cual, sin volver a preguntar al modelo. El README dice que un claim fallido se termina con `--resume`.
- 📎 **Contexto:** la política está copiada del 6. Lo nuevo es que aquí también cubre `ask_for_decision`, que da `RuntimeError`, y que el fallo queda guardado.
- 🧪 **Cómo lo pruebas tú:** no se puede a mano, porque depende de un error del modelo.
- 🤖 **Prueba automática:** en `check_batch.py`, cambiar `ConnectionError("made up")` por `RuntimeError("made up")` en `MadeUpModel`: la comprobación de los 3 intentos da `FAIL`. En memoria se probaron los dos casos, y el de la póliza siguió fallando tras dos reanudaciones. Con el arreglo del comentario #4, los dos se resolvieron.
- 🔧 **Estado:** arreglado (2026-12-29): se reintenta cualquier error (`retry_on=Exception`), y al modelo se le dice que la póliza no existe para que la corrija (en `shared/tools.py`, así que vale para todos). Pruebas: secciones 3 y 9. El 6 usaba la misma política y también está arreglado.

### #5 · 🟡 LOW · Al reanudar, el resumen puede decir que no espera nadie

**Qué pasa:** `Waiting for a person` solo cuenta los claims trabajados ahora, no los que ya esperaban.

- 📍 **Dónde:** `dispatcher.py:117` y `dispatcher.py:183`.
- ⚠️ **Por qué importa:** quien lo lea puede creer que no queda nada por firmar.
- 🧪 **Cómo lo pruebas tú:** reanuda un lote con claims esperando y compara con `review_claims.py <lote>`.

    ➜ Si falla ves: `Waiting for a person: 0`. Si está bien ves: el número real.
- 🤖 **Prueba automática:** se reprodujo en memoria, ya borrada: el resumen decía 0 y esperaban 2.
- 🔧 **Estado:** arreglado (2026-12-29): cuenta los que esperan en todo el lote. Prueba: sección 5.

### #6 · 🟡 LOW · Tres textos no dicen toda la verdad

**Qué pasa:** son detalles, unidos en un solo hallazgo. Va sin comentario en el código porque afecta sobre todo a ficheros que no son `.py`.

- 📍 **Dónde y qué:**
    - `.env.example:5` dice que `DATABASE_URL` es «Only for experiment 5». El 7 también la necesita.
    - `README_ES.md:71` y `README.md:71` del experimento 7: si el corte llega justo después de la firma, antes de guardar ese paso, el claim sigue saliendo como «esperando», no como `Half done`. No es peligroso: al decidir otra vez vale la primera firma.
    - `run_langsmith.py:74`: con un lote que no existe, el mensaje dice «has 0 claims» y aconseja revisar `--dataset` y `TINY`, en vez de decir que el nombre está mal.
- ⚠️ **Por qué importa:** quien siga esos textos puede buscar el problema donde no está.
- 🧪 **Cómo lo pruebas tú:** abre `.env.example` y lee la línea 5.

    ➜ Si falla ves: solo el experimento 5. Si está bien ves: el 5 y el 7.
- 🤖 **Prueba automática:** el segundo punto se vio con cortes provocados en memoria. Los otros dos, leyendo el código.
- 🔧 **Estado:** arreglado (2026-12-29): corregidos los tres.

## 2️⃣ Confianza

- ✅ **Verificados ejecutando:** #1, #2 (casos a y c), #3, #4, #5 y el segundo punto de #6. **Leyendo el código:** #2 (caso b y lo relacionado) y el resto de #6.
- ❓ **Sospechas sin confirmar:** ninguna.
- 🗑️ **Descartado:**
    - **Pagar dos veces o perder pasos por un corte:** se provocó un fallo antes y después de cada guardado de un claim, aprobándolo y rechazándolo (52 casos). Todos acabaron bien, con una sola llamada al agente y una a la decisión.
    - **Dos personas a la vez:** 30 carreras reales entre aprobar y rechazar. Siempre valió una sola decisión y el pago coincidió con ella.
    - **Notas de tiempo al reanudar:** no se guardan, y `compare_experiments_from_langsmith.py` ya no las sustituye por la duración en LangSmith.
    - **Experimentos anteriores:** en `shared/` solo cambian comentarios, textos y el valor que devuelve `run_experiment`, que los demás no usan.
    - **Código parecido al del 5 y el 6:** es a propósito, así que no se cuenta.

## 3️⃣ No revisado

- **Postgres de verdad.** Las pruebas usaron el guardado en memoria de LangGraph y una base de datos falsa. El SQL de `database.py` solo se leyó.
- **LangSmith de verdad.** Se comprobó en la librería instalada que `create_feedback` acepta esos parámetros, pero no se envió nada.
- **`check_batch.py` completo.** Sus comprobaciones se lanzaron en memoria: 22 de 24 dieron `PASS`. Las otras 2 son las del corte del programa, que en memoria no se puede imitar matando el proceso. Ese corte se probó aparte, restaurando una copia del estado, y salió bien.
- **Los 12,7 s y 4,0 s del README.** No se volvieron a medir.

Ficheros abiertos: todos los de `experiments/7-graph_parallel_agents_human_approval/` (`README.md`, `README_ES.md`, `check_batch.py`, `claim_graph.py`, `database.py`, `dispatcher.py`, `review_claims.py`, `run_langsmith.py`); `experiments/6-graph_parallel_agents/graph.py` y `run_langsmith.py`; `experiments/5-graph_agent_human_approval/graph.py` y `run_langsmith.py`; de `experiments/shared/`: `langsmith_run.py`, `model.py`, `settings.py`, `scoring.py`, `structured_decision.py`, `claims.py`, `reports.py`, `payout_calculator.py`, `tools.py`, y parte de `agent.py` y `prompts.py`; `experiments/compare_experiments_from_langsmith.py`, `run_experiment_with_various_models.py` y parte de `export_rationales_from_langsmith.py`; el diff de `README.md`, `README_ES.md`, los README del 6 y `score_guide.py`; solo búsquedas en `.env.example`, `pyproject.toml` y los README del 5; de la skill `review-and-qa`: `code-review.md`, `analysis-checklist.md`, `scope-and-quality-bar.md`, `comment-format.md` y las dos plantillas; partes de las librerías instaladas `langgraph` (`_retry.py`), `langgraph.checkpoint.postgres` y `langsmith` (`client.py`, `run_trees.py`, `evaluation/_runner.py`).
