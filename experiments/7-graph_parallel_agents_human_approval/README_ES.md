# Experimento 7: varios agentes a la vez, y una persona que decide los pagos altos

[English](README.md) | Español | [Guía principal](../../README_ES.md)

Junta los dos anteriores: el agente del [experimento 5](../5-graph_agent_human_approval/README_ES.md), que se para si un pago necesita a una persona, y el reparto del [6](../6-graph_parallel_agents/README_ES.md), que trabaja varios claims a la vez. Si no los conoces, empieza por ellos.

```
list_claims → work_claim (claim 1) → pagado                         ┐
            → work_claim (claim 2) → más de 1.000 $: espera         ├→ summary
            → work_claim (claim 3) → rechazado o pasado a persona   ┘
                                          ⋮
                  mañana: una persona aprueba (se paga) o rechaza (no se paga) el claim 2
```

**La idea clave: cada claim tiene su propio hilo** (`thread_id`), donde se guardan sus pasos. Es como dar a cada caso su carpeta: uno puede quedarse abierto en la mesa de Dana mientras los demás se cierran. Con una sola carpeta para todos, el primer claim que esperase dejaría el lote entero sin terminar.

Eso cambia tres cosas:

- **Esperar no frena.** Un claim que necesita a una persona deja su sitio al siguiente.
- **Un fallo no empieza de cero.** En el 6, un claim que falla repite todas sus llamadas al modelo. Aquí sigue desde su último paso guardado.
- **Un corte no pierde el lote.** Al reanudarlo, solo se trabaja lo que faltaba.

## Por qué importa en un negocio

Los agentes terminan 25 casos en segundos, pero una persona no los revisa a esa velocidad. El cuello de botella deja de ser la máquina y pasa a ser la cola de firmas. Por eso conviene preguntarse:

- ¿Cuántos casos van a llegar a una persona? `needs_approval` dice cuántos esperan una firma. Suma los que el agente deriva (`refer`), porque esos también los decide una persona.
- ¿Está bien puesto el límite? Si la persona aprueba casi todo, quizá pueda subir. Si rechaza mucho, el agente necesita mejorar. Lo dice `person_approved`.

## Prepararlo

Usa la misma base de datos que el experimento 5, con la misma `DATABASE_URL`: [cómo prepararla](../5-graph_agent_human_approval/README_ES.md#prepararlo). Guarda lo suyo aparte, en el esquema `agent_evals_parallel`.

Todos los comandos se lanzan desde la carpeta `experiments`.

## Lanzarlo

Llama al modelo, así que es de pago. Empieza con `TINY = True` (5 claims):

```
uv run python 7-graph_parallel_agents_human_approval/run_langsmith.py
```

Lo primero que sale es el nombre del lote, por ejemplo `3fa9c2d1`. El lote se guarda en tu base de datos, no en LangSmith: allí solo llega al final, para puntuarlo. Si el programa se corta, o algún claim falla, termínalo con ese nombre. Si lo has perdido, `review_claims.py` lista los últimos lotes: los que tienen menos `SCORED` que `CLAIMS` están sin terminar.

```
uv run python 7-graph_parallel_agents_human_approval/run_langsmith.py --resume 3fa9c2d1
```

Usa el mismo `--dataset` y el mismo `TINY` que al lanzarlo. Con otro modelo no te deja: las notas mezclarían el trabajo de los dos. Si el lote sigue en marcha en otra ventana, tampoco. Un lote reanudado no tiene notas de tiempo ni gráfico, porque solo enseñarían una parte del trabajo.

`MAX_CONCURRENCY`, al principio del fichero, es cuántos claims se trabajan a la vez.

## Decidir sobre los claims que esperan

Es gratis, porque no llama al modelo. Sin nada detrás, lista los últimos lotes. Con el nombre de un lote, enseña qué claims esperan y por qué los aprobó el agente:

```
uv run python 7-graph_parallel_agents_human_approval/review_claims.py
uv run python 7-graph_parallel_agents_human_approval/review_claims.py 3fa9c2d1
```

Para decidir, pon el nombre de uno o varios claims, y el de la persona. Para rechazar hace falta un motivo:

```
uv run python 7-graph_parallel_agents_human_approval/review_claims.py CLM-1317-3fa9c2d1 --approve "Dana"
uv run python 7-graph_parallel_agents_human_approval/review_claims.py CLM-1317-3fa9c2d1 --reject "Dana" --reason "Falta el recibo"
```

- **Vale la primera decisión.** Si dos personas deciden lo contrario a la vez, a la segunda se le dice quién se adelantó.
- **Si el programa se corta entre la firma y el pago**, el lote suele enseñarlo como `Half done`. Se termina con `--finish`, sin volver a firmar. Si todavía sale como que espera, decide otra vez: vale la primera decisión.
- **La decisión se apunta en LangSmith**, con [`create_feedback`](../../README_ES.md#apuntar-una-nota-a-mano-create_feedback): es la nota `person_approved` del claim, 1 si se aprobó y 0 si se rechazó, con el nombre y el motivo. Su media dice en qué parte de los pagos altos la persona estuvo de acuerdo con el agente. No cambia las demás notas, que puntúan al agente. Si LangSmith falla, la decisión vale igual, y puedes enviarla después con `--send`. Si el lote aún no se había puntuado, se envía sola cuando lo terminas con `--resume`.

```
uv run python 7-graph_parallel_agents_human_approval/review_claims.py 3fa9c2d1 --send
```

## Compararlo

```
uv run python compare_experiments_from_langsmith.py 5-graph_agent_human_approval 7-graph_parallel_agents_human_approval
```

Compáralo con el 5, porque es el mismo agente. Espera decisiones y un coste parecidos: lo que baja es el tiempo del lote, `seconds_per_run`. El 5 no tiene esa nota, porque va de uno en uno; calcúlala como `seconds_per_claim` por el número de claims.

## Probarlo gratis

Esta prueba usa respuestas inventadas en lugar del modelo, y no envía nada a LangSmith. Usa tu base de datos, y al terminar borra lo que ha guardado:

```
uv run python 7-graph_parallel_agents_human_approval/check_batch.py
```

Comprueba, entre otras cosas, que los claims que esperan no frenan al resto, que tras un fallo o un corte no se repite trabajo, que un claim rechazado no se paga, que nunca se paga dos veces y que todas las decisiones llegan a LangSmith (uno inventado). Todas las líneas tienen que poner `PASS`. Los mensajes `failed` son normales: los fallos son a propósito.

## Un detalle que importa: quién guarda

La pieza de LangGraph que guarda los pasos en Postgres (`PostgresSaver`) solo atiende a uno cada vez. Si todos los agentes comparten la misma, hacen cola para guardar. Lo medimos con 25 claims a la vez y respuestas inventadas:

| | Tiempo del lote |
| --- | --- |
| Una para todos | 12,7 s |
| Una por claim | 4,0 s |

Por eso `claim_graph.py` se construye una vez por claim. Las conexiones sí se comparten, 10 como máximo (`MAX_CONNECTIONS`, en `database.py`), porque el [plan gratuito de Supabase](https://supabase.com/docs/guides/platform/compute-and-disk) admite 15 en este modo.
