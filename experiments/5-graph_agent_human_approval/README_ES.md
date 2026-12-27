# Experimento 5: un grafo que se para a esperar una firma

[English](README.md) | Español | [Guía principal](../../README_ES.md)

Todos los comandos se lanzan desde la carpeta `experiments`.

El agente del experimento 5 trabaja con la misma calculadora que el 3, pero escrito como un grafo de LangGraph: una serie de pasos conectados. Después de cada paso guarda su estado (un *checkpoint*) en una base de datos Postgres de [Supabase](https://supabase.com), que tiene un plan gratuito.

```
agent ⇄ tools → decide → ¿aprueba más de 1.000 $? ─ sí → approval (espera a una persona) → pay
                                                  └ no → pay
```

Si es `refer` o `decline`, termina después de `decide`, sin pagar nada. Los pagos no son reales: cada uno es solo una fila en una tabla.

Esto aporta dos cosas que los demás no tienen. **Se para de verdad** cuando hace falta una firma, y puede esperar horas o días. Y **si el programa se corta**, continúa desde el último paso guardado.

## Prepararlo

1. Crea un proyecto en Supabase, con una contraseña de solo letras y números. También sirve uno que ya tengas: todo se guarda en un esquema propio, `agent_evals`.
2. Pulsa **Connect**, luego **Direct**, y elige **Session pooler**. Copia la dirección y pon tu contraseña donde dice `[YOUR-PASSWORD]`.
3. Pégala en tu `.env`, en `DATABASE_URL`.

Las tablas se crean solas. Un proyecto gratuito se pausa tras una semana sin uso; si no conecta, míralo en Supabase.

## Lanzarlo y compararlo

```
uv run python 5-graph_agent_human_approval/run_langsmith.py --dataset harder
uv run python compare_experiments_from_langsmith.py 3-agent_calculator 5-graph_agent_human_approval --dataset harder
```

La nota se pone en `decide`, así que un claim puntúa aunque se quede esperando la firma. `harder` es el dataset con más pagos altos: 12 de 25, frente a 5 en `even-harder`.

Al terminar el experimento se abre en el navegador la [matriz de confusión](../../README_ES.md#tu-primera-evaluación).

**Compáralo con el 3, y espera notas parecidas.** El agente sabe lo mismo: guardar los pasos no le da información nueva. Si salen parecidas, es buena señal: has añadido pausas y recuperación sin empeorar las decisiones. `seconds_per_claim` incluye el tiempo de guardar en la base de datos.

## Ver los claims que esperan y aprobarlos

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

## Comprobar que aguanta

Las notas no dicen si el agente se para cuando debe o si sobrevive a un corte. Eso lo mira esta prueba, con respuestas inventadas en lugar del modelo, así que es gratis:

```
uv run python 5-graph_agent_human_approval/check_durability.py
```

Comprueba que se para solo por encima de 1.000 \$, que sigue donde estaba después de cortar el programa a la fuerza, que un pago cortado se puede terminar y que nunca paga dos veces. Todas las líneas tienen que poner `PASS`. Usa tu base de datos y al terminar borra lo que ha guardado.

## Si lo llevas a producción: una tabla propia para las ejecuciones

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
