# Experimento 7: varios agentes a la vez, con aprobación humana (`7-graph_parallel_agents_human_approval`)

**Objetivo:** el agente del experimento 5, trabajando varios claims a la vez como el 6. Los que pasan de 1.000 $ se quedan esperando una firma sin frenar a los demás. Si el programa se corta, el lote sigue donde estaba. Se espera el mismo acierto que en el 5, en mucho menos tiempo.

**En la práctica:** lanzas 25 claims. Unos 11 quedan esperando firma y el resto termina. Mañana abres la lista del lote, firmas unos y rechazas otros.

## Decidido (2026-12-29)
1. **La persona puede aprobar y rechazar.** Un claim rechazado no se paga, y se guarda quién lo rechazó y por qué. El 5 no se toca.
2. **Su decisión se apunta también en LangSmith** con `create_feedback()`, en la fila de ese claim en el experimento: 1 si aprueba, 0 si rechaza, con el motivo. Si LangSmith falla, la firma vale igual y se avisa.
3. **La prueba gratuita se lanza en el Supabase de la usuaria**, en el esquema `agent_evals_parallel`, y borra sus claims al acabar.
4. Rama `parallel-human-approval`, creada desde `main` con la PR #5 ya fusionada.

## Tramos (todo en un solo commit al final, decidido el 2026-12-29)
- [x] **A.** Grafo de un claim, base de datos, reparto y `check_batch.py` (pasos 1 a 5). Escrito y probado el 2026-12-29: 24 de 24 en Supabase. Revisión de código hecha: 7 hallazgos, 6 arreglados y 1 descartado.
- [x] **B.** `run_langsmith.py`, `review_claims.py` y la nota en LangSmith (pasos 6 a 8). Probado con un modelo y un LangSmith falsos: lanzar, cortar, reanudar, aprobar, rechazar y terminar un pago cortado.
- [x] **C.** Los README (paso 9).
- [x] Revisión de código de todo y revisión crítica: 9 problemas entre las dos, arreglados el 2026-12-29. `check_batch.py`: 31 de 31 en Supabase.
- [x] Pruebas a mano con el modelo real: 7 de 7 bien (`review/experimento-7-revision-manual.md`).

## Pasos
1. **`claim_graph.py`, el grafo de un claim:** los mismos pasos del 5, más el rechazo. Cada claim tiene su propio hilo (`thread_id`). Lo copio en la carpeta nueva, porque prefieres experimentos independientes.
2. **`database.py`:** como el del 5, con dos cambios.
   - Un esquema propio, `agent_evals_parallel`. Si compartiera el del 5, la lista de pendientes del 5 mostraría también los claims del 7.
   - Una tabla `batches`: qué claims lleva cada lote y con qué hilo. Sin ella, tras un corte no se sabría qué faltaba.
3. **`dispatcher.py`, el que reparte:** como el del 6 (`Send`, `max_concurrency`, `give_up` y resumen). Un claim que espera firma cuenta como trabajado y deja libre su plaza.
4. **Reintentos mejores que en el 6:** allí, un claim que falla empieza de cero. Aquí sigue desde su último paso guardado, y no se repiten (ni se pagan) las llamadas de los pasos anteriores.
5. **Que guardar no frene a los agentes:** la pieza de LangGraph que guarda en Postgres solo atiende a uno cada vez. Cada claim tendrá la suya, con 10 conexiones como máximo: el plan gratuito de Supabase admite 15 a la vez.
6. **`run_langsmith.py`:** lanza un lote nuevo, lo puntúa y abre el gráfico. Con `--resume LOTE` termina uno que se cortó: los claims acabados no se repiten. Sus tiempos no sirven para comparar, y lo avisará.
   - Se puntúa la decisión del agente, no la de la persona, para poder compararlo con los demás.
7. **`review_claims.py`, para la persona (gratis):** lista los pendientes de un lote, enseña cada caso, y aprueba o rechaza uno o varios. También termina un pago que se cortó, como en el 5.
8. **En LangSmith**, el lote será una sola traza, como en el 6. Cada claim llevará su `thread_id`, para encontrarlo en la base de datos.
9. **README del 7, en inglés y español**, y su fila en los principales. Actualizo los textos que ya hablan del «siguiente experimento».

## Lo que ya he comprobado gratis, en memoria
- Con un hilo por claim, uno que se para a esperar no detiene el lote, y después se puede firmar por separado.
- Un claim que falla y se reintenta sigue desde su último paso guardado. Visto también con Postgres el 2026-12-29.
- Con 25 a la vez y respuestas inventadas, el lote tarda 4,0 s si cada claim guarda por su cuenta, y 12,7 s si comparten el guardado.

## Comprobación
- **Sin gastar en el modelo:** `check_batch.py`, con respuestas inventadas. Mira que una firma pendiente no frene el lote, que un reintento no repita pasos, que tras un corte se termine solo lo que faltaba, que un rechazo no pague y que nunca se pague dos veces. Escribe en tu Supabase y borra lo suyo al acabar, así que lo lanzas tú o te pido permiso.
- **De verdad, lo lanzas tú:** primero 5 claims, después 25, y el experimento 5 con los mismos 25 para comparar. Son unos céntimos en total: 25 claims del 6 costaron alrededor de 1, y el 5 y el 7 hacen una llamada más por claim.
- **Al terminar:** revisión con `review-and-qa` y guion de pruebas a mano, como en el 6.

## Lo que no entra
- Una pantalla web para firmar, avisos por correo o pagos reales.
- Que la persona corrija el importe: solo aprueba o rechaza.

## Para después
- El 7 no avisa cuando `MAX_REQUESTS_PER_MINUTE` está puesto (el 6 sí).
- Comparar el 5 y el 7 con los 25 claims (`TINY = False`, unos 2 céntimos cada uno), para ver si acierta igual en menos tiempo.
- El GIF del README principal enseña la salida de la terminal antes de los colores nuevos.

## Arreglado también en los experimentos anteriores (2026-12-30)
- **Póliza que no existe:** la calculadora (`shared/tools.py`) se lo dice al modelo para que la corrija. Antes fallaba el claim entero. Vale para el 3, el 4, el 5, el 6 y el 7.
- **Reintentos del 6:** se reintenta cualquier error, como en el 7.
- **Cortes del 5 al guardar un paso:** un claim aprobado podía quedarse sin pagar, sin que se pudiera aprobar ni terminar. Ahora sale en la lista y se termina con `--finish`.
- **`DATABASE_URL` mal escrita en el 5:** sale un mensaje claro.

## Comentarios de CodeRabbit en la PR #6 (2026-12-30)
- **`check_batch.py --dataset even-harder`:** daba 28 de 31, porque el programa que se corta a propósito cargaba los claims de `harder`. Ahora recibe el mismo dataset.
- **Si fallaba el informe, los claims se quedaban sin enlazar con LangSmith.** Ahora se enlazan antes del informe, y después de cada repetición: con `N_TIMES` mayor que 1, si una falla, las anteriores ya están enlazadas.
