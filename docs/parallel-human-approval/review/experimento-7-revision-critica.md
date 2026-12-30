# Revisión crítica: experimento 7, varios agentes a la vez con aprobación humana

Fecha: 2026-12-29 · Historia: experimento 7 (`7-graph_parallel_agents_human_approval`) · Diff: rama `parallel-human-approval`, sin commit · Contestada por: agente juez nuevo, Claude Opus 5.6 · Revisión de código: según `PLAN-ACTUAL.md`, hecha la del tramo A (7 hallazgos) y pendiente la del B; este juez no ha abierto su informe

> «En memoria» quiere decir: el código real del 7, con un modelo, un LangSmith y unas tablas de mentira, sin red. Las rutas sin carpeta son de `experiments/7-graph_parallel_agents_human_approval/`.

**En resumen:** lo principal funciona. Esperar una firma no frena el lote, un corte no repite trabajo y nada se paga dos veces. Los fallos están alrededor: la decisión de la persona no siempre llega a LangSmith, y un lote se puede reanudar con otro modelo sin que nadie avise.

## 1️⃣ Las 7 preguntas

### 1. ¿Sigue los patrones del repo y las normas de código limpio?

- **Imité:** `5-graph_agent_human_approval/graph.py` y `database.py` · un grafo que guarda cada paso en Postgres y se para con `interrupt()`. Y `6-graph_parallel_agents/graph.py` · un repartidor que lanza un `Send` por claim, reintenta y no pierde el lote si uno falla. Copiarlos es a propósito.
- **Patrón nuevo (y por qué):** tres, y los tres hacen falta. Un grafo por claim (`dispatcher.py:164`), para que los agentes no hagan cola al guardar. La tabla `batch_claims` (`database.py:33`), para saber qué faltaba tras un corte. La tabla `reviews` (`database.py:44`), para que valga solo la primera decisión.

### 2. ¿Cambió más de lo pedido?

- `claim_graph.py` · nuevo · el grafo de un claim, la decisión de la persona y la respuesta que se puntúa
- `database.py` · nuevo · esquema propio, tablas de lotes, decisiones y pagos
- `dispatcher.py` · nuevo · reparte, reintenta, reanuda y resume
- `run_langsmith.py` · nuevo · lanza o reanuda un lote y lo puntúa
- `review_claims.py` · nuevo · lista, aprueba, rechaza y termina pagos cortados
- `check_batch.py` · nuevo · la prueba sin modelo
- `README.md` y `README_ES.md` del 7 · nuevos · la guía
- `experiments/shared/langsmith_run.py` · modificado · `run_experiment` devuelve ahora las filas de LangSmith (3 líneas). Los demás experimentos no usan ese valor
- `experiments/compare_experiments_from_langsmith.py` · modificado · no inventa tiempos para un lote reanudado
- `model.py`, `score_guide.py`, `scoring.py`, `settings.py` y `structured_decision.py` de `shared/`, los README principales y los del 6 · modificados · solo textos
- **Fuera de lo pedido:** la explicación de `create_feedback` en los README principales está reescrita entera. Encaja con la decisión 2 del plan y se entiende mejor · **Duplicados o lógica mezclada:** solo las copias del 5 y del 6, que son a propósito

**El plan, punto por punto:**

| Punto | ¿Se cumple? |
| --- | --- |
| Decisión 1: aprobar y rechazar | Sí. `check_batch` 2 y 7 |
| Decisión 2: apuntarlo en LangSmith | **A medias.** En el caso normal sí; en cuatro casos se pierde (problema 1) |
| Decisión 3: prueba en Supabase, que borra lo suyo | Sí, por la salida entregada y `check_batch.py:213`. No he podido mirar la base de datos |
| Pasos 1, 2 y 3: grafo, tablas y reparto | Sí |
| Paso 4: reintentar desde el último paso | Sí. `check_batch` 3 y 4 |
| Paso 5: guardar sin frenar | Sí en el código. Los 4,0 s y 12,7 s no los he podido repetir |
| Paso 6: lanzar, puntuar y `--resume` | **A medias.** Funciona, pero no comprueba el modelo (problema 2) |
| Paso 7: `review_claims.py` | Sí. Probado en memoria |
| Paso 8: una sola traza, con `thread_id` | El `thread_id` va en la respuesta (`claim_graph.py:186`). La traza única no la he podido ver: necesita LangSmith |
| Paso 9: README y textos | **A medias.** Queda un texto sin actualizar y uno que se queda corto (problemas 4 y 5) |
| Prueba con el modelo real y comparación con el 5 | Pendiente, y el plan ya lo dice. «Mismo acierto en menos tiempo» aún no está demostrado |

⚠️ Problema 4: `.env.example:5` sigue diciendo que `DATABASE_URL` es «Only for experiment 5», y el 7 no arranca sin ella. 🧪 Cómo verlo: abre `.env.example` y lanza el 7 sin esa variable; sale «DATABASE_URL is missing: experiment 7 saves its state in a Postgres database».

Resuelto (2026-12-29): dice «experiments 5 and 7».

⚠️ Problema 5: `README_ES.md:27` del 7 (y la misma línea de `README.md`) dice que `needs_approval` cuenta cuántos casos llegan a una persona. Faltan los `refer`, que también decide una persona según la tabla del README principal. 🧪 Cómo verlo: `needs_approval` solo mira los `approve` de más de 1.000 $ (`shared/scoring.py`). En `harder`, el agente perfecto tiene 0,48, y además pasa a una persona un 24 % de los claims (`straight_through` 0,76).

Resuelto (2026-12-29): los dos README explican que hay que sumar los `refer`.

### 3. ¿Qué alternativas descartó y por qué?

- Un solo hilo para todo el lote → un claim esperando dejaría el lote sin terminar.
- Un solo `PostgresSaver` para todos → los agentes harían cola para guardar (12,7 s frente a 4,0 s, según el plan).
- Compartir el esquema del 5 → su lista de pendientes mostraría los claims del 7.
- Compartir el código del 5 y del 6 → se prefieren carpetas independientes.
- Mirar `next` para saber si un claim quedó a medias → si el corte llega mientras se guarda, `next` sale vacío. Por eso mira `tasks` (`claim_graph.py:127`).

### 4. ¿Hay casos límite probados?

- **Entrada vacía:** `check_batch.py`, reanudar un lote ya terminado ➜ `PASS  finishing it again does nothing`. `review_claims.py --approve Dana`, sin claims ➜ `error: write the names of the claims too`. Sin `DATABASE_URL` ➜ mensaje claro.
- **Datos corruptos:** nombre de claim inventado ➜ `nope: not done. nope has nothing to finish here`. Lote inventado ➜ se para, pero el mensaje confunde (problema 3). `DATABASE_URL="hola"` ➜ sale un error largo de Python, no el mensaje claro (problema 6).
- **Fallo de red o timeout:** `check_batch.py` 3, 4, 5 y 6 ➜ `24 of 24 checks passed` (salida entregada, no lanzada por mí). Base de datos apagada ➜ `Could not connect to the database: ... Connection refused`, sin enseñar la contraseña. LangSmith caído, en memoria ➜ `It could not be noted in LangSmith (ConnectionError). The decision is valid all the same`.
- **Permisos insuficientes:** no hay usuarios ni permisos: quien lanza el programa escribe el nombre que quiera. Sin nombre, o al rechazar sin motivo, no deja (`check_batch` 2).
- **Sin prueba guardada:** `check_batch.py` no toca `run_langsmith.py`, `review_claims.py` ni la nota de LangSmith. El plan dice que se probaron con un modelo y un LangSmith falsos, pero esa prueba no está en el repo. Ahí están los problemas 1, 2 y 3.
- También ejecuté: `python -m compileall experiments` ➜ sin errores. `check_parallel.py` del 6 ➜ `14 of 14 checks passed`.

⚠️ Problema 6: si `DATABASE_URL` está mal escrita, sale un error largo de Python. `database.py:82` solo recoge `OperationalError`, y este es `ProgrammingError`. El 5 tiene la misma línea. 🧪 Cómo verlo: `DATABASE_URL="hola"` y `review_claims.py` ➜ `psycopg.ProgrammingError: missing "=" after "hola"`. Ese texto repite parte de lo escrito.

Resuelto (2026-12-29): sale un mensaje corto, que no enseña la dirección porque lleva la contraseña. El 5 también está arreglado.

### 5. ¿Es lo más simple?

- Son 830 líneas de código y 222 de prueba. No sobra ninguna pieza entera: cada una responde a un punto del plan.
- Si tuviera que dejarlo en la mitad de código, sobraría: la reanudación con sus casos (`find_done_answers`, `MEASURES`, `continued`, `--resume`), la lista de los últimos lotes y `--finish`. Las tres cosas están pedidas en el plan o ayudan a usarlo.

### 6. ¿Cumple las reglas de seguridad y errores?

- **Zonas sensibles:**
  - `claim_graph.py:89` · decide si se paga o se pregunta a una persona (dinero)
  - `claim_graph.py:95` · solo paga lo aprobado
  - `claim_graph.py:150` · acepta o rechaza la decisión de la persona
  - `database.py:143` · guarda solo la primera decisión
  - `database.py:156` · paga una sola vez por hilo
  - `database.py:182` · borra un lote; solo lo usa la prueba
  - `review_claims.py:78` · envía a LangSmith el nombre y el motivo de la persona
  - `run_langsmith.py:42` y `:47` · llamadas de pago al modelo
- **Dónde se valida y limpia lo que viene de fuera:** nombre y motivo en `claim_graph.py:155`; argumentos en `review_claims.py:104`; lote y claims en `dispatcher.py:157`; respuesta del modelo en `shared/structured_decision.py`. Las consultas pasan los datos con `%s`, sin pegarlos en el SQL.
- **Secretos del flujo y cómo se comprobó que no salen en registros, errores ni interfaz:** `DATABASE_URL`, `LANGSMITH_API_KEY` y `OPENROUTER_API_KEY`. Con una contraseña inventada y la base de datos apagada, el error no la enseña. Si la contraseña lleva una `@` sin codificar, sí enseña el trozo de detrás: `failed to resolve host 'RET@127.0.0.1'` con la contraseña `SEC@RET`. Sale solo en su terminal, y el 5 se conecta igual.

### 7. ¿Dónde falla y qué suposiciones oculta?

⚠️ Problema 1: la decisión de la persona puede no llegar nunca a LangSmith, y no hay forma de apuntarla después. Así, la media de `person_approved` sale con menos decisiones de las que hubo. Pasa en cuatro casos:
  - **a)** El pago se corta y se termina con `--finish`: `finish` (`review_claims.py:95`) no apunta nada, ni avisa.
  - **b)** La persona decide antes de que el lote se haya puntuado, y luego se reanuda: avisa al decidir, pero al reanudar no se apunta (`run_langsmith.py:103`).
  - **c)** La persona decide y después se reanuda el lote porque falló un claim: se crea otro experimento en LangSmith, y la decisión se queda en el antiguo.
  - **d)** LangSmith falla al apuntarla: avisa, pero al repetir el comando dice que ya está decidido.

  🧪 Cómo verlo, en memoria: aprobar con el pago roto y luego `--finish` ➜ `finished`, pagado a nombre de Dana y ninguna nota nueva. Para c: tras `--resume`, el claim apunta a `exp2` y la nota sigue en `exp1`.


Resuelto (2026-12-29): la base de datos recuerda qué decisiones están ya en LangSmith. Las que faltan se envían al puntuar el lote, al decidir, con `--finish` o con `review_claims.py LOTE --send` (`langsmith_notes.py`).

⚠️ Problema 2: `--resume` no comprueba el modelo. La tabla `batch_claims` (`database.py:33`) no guarda con cuál se lanzó, y el experimento se apunta con el modelo de ahora. La comparación de modelos daría a uno las respuestas de otro. Es fácil que pase con `run_experiment_with_various_models.py`: el comando que sale para reanudar (`run_langsmith.py:70`) no lleva el modelo, así que usaría el primero de la lista. 🧪 Cómo verlo, en memoria: lote hecho con `openai/gpt-6-luna`, cortado antes de puntuar y reanudado con `meta/muse-ember` ➜ 0 llamadas al modelo, ningún aviso, y el experimento queda como `meta/muse-ember`.

Resuelto (2026-12-29): el lote guarda su modelo, y no se puede reanudar con otro (`why_not_resume`).

⚠️ Problema 3: si te equivocas en el nombre del lote, el mensaje te manda a mirar otra cosa (`run_langsmith.py:74`). 🧪 Cómo verlo, en memoria: `--resume typo1234` ➜ `Batch typo1234 has 0 claims, and they are not the 5 that were given. To finish a batch, use the same --dataset and the same TINY it was launched with`. Lo que pasa es que ese lote no existe.

Resuelto (2026-12-29): ahora dice «There is no batch typo1234» y cómo ver los últimos.

⚠️ Problema 7: al reanudar, el resumen dice cuántos esperan firma contando solo lo trabajado ahora (`dispatcher.py:117` y `:183`). 🧪 Cómo verlo, en memoria: lote con 4 claims esperando, reanudado sin nada pendiente ➜ `Waiting for a person: 0`.

Resuelto (2026-12-29): cuenta los que esperan en todo el lote.

Límites y suposiciones, sin fallo comprobado:

- Nada impide reanudar un lote que todavía se está trabajando en otra ventana. Se pagarían dos veces las llamadas al modelo; el pago del claim, no.
- Con `N_TIMES` mayor que 1, las filas de LangSmith se guardan al final de todas las repeticiones (`run_langsmith.py:103`). Si falla la segunda, las decisiones del primer lote tampoco se apuntarán.
- El 6 avisa si `MAX_REQUESTS_PER_MINUTE` está puesto, porque entonces casi no se gana tiempo. El 7 no avisa.
- Mirar un lote lee los claims de uno en uno (`review_claims.py:51`). Con 25 va bien; con miles sería lento.

**Revisión de código:** según el plan, la del tramo A está hecha y la del B está pendiente. Hay que hacerla antes del commit.

## 2️⃣ Antes de fusionar (para ti, 3 minutos)

1. Lee solo: las tablas (`database.py:33` a `:62`), lo que guarda cada claim (`claim_graph.py:33`), `check_batch.py` y las zonas sensibles de la pregunta 6.
2. Mira `check_batch_output.txt` (24 de 24) y provoca un error a propósito: el del problema 3 es gratis, `--resume typo1234`. Se para antes de llamar al modelo, aunque se conecta a Supabase y a LangSmith.
3. Si el agente no explica por qué escribió algo, se borra y se pide más simple.

Ficheros abiertos: `references/critical-review.md` y `assets/critical-review.template.md` de la skill; `docs/parallel-human-approval/PLAN-ACTUAL.md`; `check_batch_output.txt`; `.env.example`; `README_ES.md` (diff y búsquedas) y `README.md` (principio del diff y búsquedas); del 7, los 8 ficheros; del 5, `graph.py` y `run_langsmith.py` enteros, y `database.py` y los README por búsquedas o comparación; del 6, `graph.py` y `run_langsmith.py` (casi enteros), `check_parallel.py` (ejecutado) y el diff de `README_ES.md`; de `experiments/`, `compare_experiments_from_langsmith.py` (en parte) y `run_experiment_with_various_models.py`; de `shared/`, `langsmith_run.py`, `claims.py`, `structured_decision.py`, `settings.py`, `scoring.py`, `model.py`, `reports.py` y `score_guide.py` (los cinco últimos, en parte); de las librerías, `langsmith/client.py` (`create_feedback`).
