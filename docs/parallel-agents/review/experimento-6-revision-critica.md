# Revisión crítica: Experimento 6, varios agentes a la vez

Fecha: 2026-12-27 · Historia: «Experimento 6: varios agentes a la vez» · Diff: `ae836d6..8733afc` (f2a22d7, cambio de nombres; 8733afc, experimento 6) · Contestada por: agente juez nuevo, Claude Opus 5.6 · Revisión de código: en curso, en `experimento-6-revision-codigo.md`

> La contesta un agente juez nuevo, no quien construyó. Las pruebas propias usan el código real con sustitutos locales: el modelo es un servidor HTTP en `127.0.0.1` y LangSmith es un cliente falso. No se ha llamado a ningún modelo de pago ni a LangSmith.

**Resumen:** el reparto, los reintentos y los experimentos 1 a 5 funcionan en lo que he probado. Hay 3 problemas verificados: dos dan tiempos engañosos (preguntas 4 y 7) y uno es leve (lote vacío, pregunta 4).

## 1️⃣ Las 7 preguntas

### 1. ¿Sigue los patrones del repo y las normas de código limpio?

- **Imité** (deducido del código): `experiments/5-graph_agent_human_approval/graph.py` · una función construye el grafo y recibe el agente desde fuera, para poder probarlo gratis con uno inventado. También `experiments/3-agent_calculator/run_langsmith.py`: un `run_langsmith.py` corto, con solo lo que distingue al experimento.
- **Patrón nuevo (y por qué):**
  - `work_batch` en `experiments/shared/langsmith_run.py:121` · primero se trabaja el lote entero y luego `evaluate` solo puntúa respuestas ya hechas (`look_up`, línea 74). Hace falta para que el reparto lo haga LangGraph y no LangSmith.
  - `measure_calls()` con `ContextVar` en `experiments/shared/model.py:26-46` · un cronómetro por reclamación. Sustituye al contador común, que en paralelo mezclaría las esperas de los agentes.

### 2. ¿Cambió más de lo pedido?

Son 35 ficheros, +1284 y −492 líneas.

- `experiments/6-graph_parallel_agents/graph.py` · nuevo · reparto con `Send`, reintentos, `give_up` y `summary`
- `experiments/6-graph_parallel_agents/run_langsmith.py` · nuevo · el agente del 3, `MAX_CONCURRENCY` y el lanzamiento
- `experiments/6-graph_parallel_agents/check_parallel.py` · nuevo · prueba gratuita
- `README.md` y `README_ES.md` de las carpetas 4, 5 y 6 · nuevos · una guía por experimento
- `README.md`, `README_ES.md` · modificados · resumen, enlaces, notas nuevas y `create_feedback`
- Carpetas 1 a 5 · renombradas · nombres, números y comandos; la 5 devuelve además `replies_429`
- `experiments/shared/model.py` · modificado · cronómetro por reclamación y recuento de 429
- `experiments/shared/agent.py`, `structured_decision.py` · modificados · usan el cronómetro nuevo
- `experiments/shared/langsmith_run.py` · modificado · `work_batch` y `metadata`
- `experiments/shared/scoring.py`, `score_guide.py` · modificados · notas de tiempo y reintentos, y su explicación
- `experiments/shared/reports.py` · modificado · gráfico de barras `show_timeline`
- `experiments/shared/settings.py`, `claims.py`, `.env.example` · modificados · comentarios y números
- `compare_experiments_from_langsmith.py` · modificado · `seconds_per_claim` y columnas nuevas en `--models`
- `export_rationales_from_langsmith.py`, `run_experiment_with_various_models.py` · modificados · nombres en los ejemplos

- **Fuera de lo pedido:** nada relevante. No quedan nombres antiguos ni la palabra `speed`: la búsqueda en `.py`, `.md` y `.env.example` da 0 resultados.
- **Duplicados o lógica mezclada:** la creación del agente está copiada del 3 (`6-…/run_langsmith.py:28-32` y `3-…/run_langsmith.py:18-22`). Hoy son idénticas (`diff` sin diferencias), pero solo un comentario obliga a cambiarlas a la vez.

### 3. ¿Qué alternativas descartó y por qué?

Las tres primeras salen del plan; las dos últimas, de los comentarios del código.

- Puntuar en el nodo final, como propone el lab → lo hace LangSmith, y un grafo real no tiene las respuestas correctas.
- Dejar que un fallo definitivo pare el grafo, como en el lab → se perdería el lote entero; por eso existe `give_up`.
- Checkpoints y `thread_id` → se dejan para el experimento 7: con un hilo común, una pausa dejaría el lote sin terminar.
- Guardar los intentos en el estado del grafo → un intento que falla no devuelve nada al grafo, así que van en un diccionario aparte (`graph.py:67-68`).
- Una variable normal para el cronómetro → cada agente sumaría la espera de los otros (`model.py:24-25`).

### 4. ¿Hay casos límite probados?

- **Prueba del repo:** `python 6-graph_parallel_agents/check_parallel.py` ➜ `10 of 10 checks passed`, en 5 ejecuciones seguidas. Con máximos de 1, 5 y 10, trabajan a la vez exactamente 1, 5 y 10.
- **Entrada vacía:** `judge-tests/edge.py`, lote sin reclamaciones ➜ `KeyError 'summary'`.
  - ⚠️ Problema (leve): con una lista vacía no se crea ningún `Send`, `summary` no se ejecuta y `run_dispatcher` falla (`graph.py:76` y `graph.py:145`). Hoy no ocurre desde `run_langsmith.py`, que siempre tiene reclamaciones, pero sí con la «cola» que describe `graph.py:63`. 🧪 Cómo verlo: `run_dispatcher(build_dispatcher(lambda: [], agente), 5)` ➜ `KeyError: 'summary'`.
- **Datos corruptos:** `edge.py`, el agente lanza `ValueError` o `RuntimeError` ➜ 1 intento, sin reintento; 4 respondidas y 1 fallida. Coincide con los comentarios.
- **Fallo de red o timeout:** `edge.py`, `APITimeoutError` y `APIConnectionError` ➜ 3 intentos; 4 respondidas y 1 fallida.
- **429 con el agente real:** `judge-tests/e2e.py 429` ➜ una reclamación recibe un 429 y se recupera sin que el agente lo note. Otra lo recibe siempre: 18 peticiones (3 intentos × 6 llamadas), queda como fallida y las otras 4 se puntúan.
  - ⚠️ Problema: si una reclamación falla del todo, `seconds_per_run` no la cuenta y el lote parece mucho más rápido de lo que fue. `score_run` descarta las fallidas (`shared/langsmith_run.py:64-65`) y el tiempo se calcula con las que quedan (`shared/scoring.py:187-189`). La guía promete «the whole batch… to the last one finishing» (`score_guide.py:92`). Ocurre justo cuando hay demasiados agentes, que es lo que se quiere medir al pasar de 5 a 25. 🧪 Cómo verlo: `e2e.py 429` ➜ el resumen dice `Time: 6 s` y `19 replies of '429'`; la nota dice `seconds_per_run 0.639` y `replies_429 1.0`. Que `replies_429` y `retried_claims` excluyen las fallidas sí se explica en `score_guide.py`, pero no en los README.
- **Permisos insuficientes:** `edge.py`, clave incorrecta (401) ➜ 3 intentos por reclamación y queda como fallida. Reintentar un 401 no sirve de nada, pero no rompe el lote.
- **Experimentos 1 a 5:** los cinco se importan sin errores. Con el modelo local, el 1, el 3 y el 5 (este con checkpoints en memoria) devuelven decisión, coste, segundos y 429. El 2 y el 4 solo los he importado; la vía asíncrona que usa el 4 la probé con el agente del 3 y descuenta bien la espera (reloj 1,24 s, espera 0,66 s, nota 0,58 s).
- **Comparar:** `judge-tests/compare.py` con datos falsos ➜ `compare` y `--models` funcionan con el 2, el 3 y el 6, también con resultados antiguos sin `replies_429` (sale `-`).
- **Gráfico:** `judge-tests/chart.py` ➜ una barra por intento, con segundos y tres estados. Con `NO_PLOTS` no se abre.

### 5. ¿Es lo más simple?

- Si tuviera que dejarlo en la mitad de código, sobraría:
  - Parte de `summary` y `show_summary` (`graph.py:111-159`): repiten coste, 429 y tiempos que ya dan las notas. Tener dos cálculos del tiempo del lote es lo que permite que se contradigan (pregunta 4).
  - La copia del agente del 3.
- No sobran `give_up`, el diccionario de intentos ni el cronómetro: cada uno cubre un criterio.

### 6. ¿Cumple las reglas de seguridad y errores?

- **Zonas sensibles:**
  - `experiments/shared/model.py:98-115` · llamada al modelo de pago: clave, reintentos y límite
  - `experiments/6-graph_parallel_agents/graph.py:43` y `:131` · `RetryPolicy`: multiplica las llamadas de pago, hasta 18 peticiones por cada llamada que falle siempre
  - `experiments/6-graph_parallel_agents/run_langsmith.py:25` · `MAX_CONCURRENCY`: cuántos agentes gastan a la vez
  - `experiments/shared/tools.py:25-31` · registro de la decisión; rechaza la segunda, así que repetir una reclamación no la cambia
  - `experiments/shared/scoring.py:28-34` · regla de aprobación de más de 1.000 $; el 6 solo la cuenta, no paga nada
  - `experiments/shared/langsmith_run.py:85-110` · escritura en LangSmith
- **Dónde se valida y limpia lo que viene de fuera:** los argumentos del modelo, en los tipos de `record_decision` (`shared/tools.py:15`) y en el rechazo de aprobaciones sin importe (línea 28); el coste de OpenRouter, en `shared/model.py:125`; la línea de comandos, en `shared/claims.py:47`.
- **Secretos del flujo y cómo se comprobó que no salen:** `OPENROUTER_API_KEY` y `LANGSMITH_API_KEY`. Ejecuté el experimento completo con claves falsas reconocibles, con 429 y con un error sin capturar ➜ 0 apariciones en la salida. No comprobé las trazas reales de LangSmith.

### 7. ¿Dónde falla y qué suposiciones oculta?

- ⚠️ Problema: con el límite de peticiones puesto, que es como viene el repo (`shared/settings.py:48`), el resumen da a entender que trabajar en paralelo es más lento. El tiempo del lote incluye la espera del límite, pero «one claim after another» no (`graph.py:125-126` y `:153`), y de uno en uno también habría que esperar. El aviso inicial dice que se ahorra poco tiempo, no que esta comparación no valga. 🧪 Cómo verlo: `e2e.py limit` (120 peticiones por minuto) ➜ `Time: 5 s. The same work one claim after another would be about 2 s`.
- **Un error al dibujar pierde el lote ya pagado.** `show_timeline` se ejecuta antes de puntuar (`6-…/run_langsmith.py:41`). Simulando que falla, el programa termina sin llegar a `evaluate`: las respuestas se han pagado y no hay notas. No he visto que falle en este equipo; podría pasar en uno sin navegador. `NO_PLOTS` lo evita.
- **Un corte a mitad pierde el lote entero.** Está avisado en el README del 6.
- **Tiempo máximo.** Con `timeout=120`, 6 llamadas y 3 intentos, una reclamación cuyo proveedor no responde puede ocupar su plaza unos 36 minutos (cálculo, no medido).
- **Identificadores únicos.** Dos reclamaciones con el mismo `claim_id` se mezclan: el resumen cuenta 2 y queda 1 respuesta. Los datos actuales no se repiten dentro del lote.
- **Hora local sin zona.** `now()` usa la hora del equipo (`graph.py:57`): un cambio de hora durante el lote falsearía `seconds_per_run`.
- **Sin comprobar:** el comportamiento con OpenRouter real y 25 agentes, y el aspecto de la traza en LangSmith. Requieren un lanzamiento de pago.

**Revisión de código:** en curso, en `experimento-6-revision-codigo.md`.

## 2️⃣ Antes de fusionar (para ti, 3 minutos)

1. Lee solo: `Dispatch` y `RETRY` en `6-graph_parallel_agents/graph.py`, la firma de `run_experiment` en `shared/langsmith_run.py`, `check_parallel.py` y las zonas sensibles de la pregunta 6.
2. Ejecuta, desde `experiments`, `uv run python 6-graph_parallel_agents/check_parallel.py --plot` (gratis): incluye un fallo provocado. Compara `Time` con lo que esperarías de `seconds_per_run`.
3. Si el agente no explica por qué escribió algo, se borra y se pide más simple.

## 3️⃣ Después de la revisión (lo añade quien construyó; las respuestas del juez no se han tocado)

Revisión de código: hecha, en `experimento-6-revision-codigo.md`.

- **Resuelto:** el lote vacío, los dos tiempos engañosos (preguntas 4 y 7) y el gráfico, que ahora se dibuja después de puntuar.
- **Descartado por la usuaria:** quitar la copia del agente del 3. Prefiere menos código compartido entre experimentos.
- **Sin cambios, como nota:** reintentar un 401 no sirve de nada, un corte a mitad pierde el lote, los identificadores repetidos se mezclan y la hora se guarda sin zona.
