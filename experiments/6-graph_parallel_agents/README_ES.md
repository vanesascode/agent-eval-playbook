# Experimento 6: varios agentes a la vez

[English](README.md) | Español | [Guía principal](../../README_ES.md)

Es el agente del experimento 3, sin cambios, trabajando varios claims al mismo tiempo. Los reparte un grafo de LangGraph sin modelo, el *dispatcher*:

```
list_claims → work_claim (claim 1) ┐
            → work_claim (claim 2) ├→ summary
            → work_claim (...)     ┘
```

- **`Send`** pone en marcha `work_claim` una vez por cada claim. Cada uno tiene su propio agente, y no hablan entre ellos. El curso del que sale este experimento lo llama *swarm* (enjambre).
- **`max_concurrency`** es cuántos trabajan a la vez, como máximo. Cuando uno termina, empieza el siguiente claim.
- **`summary`** se ejecuta una sola vez, cuando han terminado todos. Cuenta las decisiones, los fallos, el coste y el tiempo. No dice qué está bien: de eso se encarga LangSmith, porque en la vida real no hay una lista de respuestas correctas.

## Por qué importa en un negocio

El trabajo real llega en lotes: las reclamaciones de una mañana, las facturas de un mes o una cola de tickets de soporte.

**Tiempo y coste.** Varios agentes a la vez terminan el lote mucho antes, pero cada claim cuesta lo mismo: hace las mismas llamadas al modelo. Si caben todos a la vez, el lote tarda más o menos lo que su claim más lento, en vez de la suma de todos.

**Los cuellos de botella** casi nunca están en LangGraph, sino en lo que rodea a los agentes:

- Los límites de peticiones y de tokens por minuto del proveedor del modelo.
- Las conexiones y los bloqueos de la base de datos, o las APIs internas de la empresa.
- Las personas que revisan después: auditorías, excepciones y aprobaciones.

**La pregunta práctica:** ¿qué procesos por lotes de tu empresa ganarían más si tardaran minutos en vez de horas, sin que revienten los sistemas de los que dependen?

Escalar con agentes es barato de programar, pero caro o frágil si no respetas los límites de tu infraestructura.

## Lanzarlo

Todos los comandos se lanzan desde la carpeta `experiments`.

**1. Comprueba que no hay límite de peticiones por minuto.** En `shared/settings.py` tiene que poner `MAX_REQUESTS_PER_MINUTE = None`, que es como viene. Con el límite puesto, las llamadas de todos los agentes salen de una en una, y trabajar varios claims a la vez casi no ahorra tiempo. [Qué es este límite](#el-límite-de-peticiones-por-minuto).

**2. Empieza con pocos**, con `TINY = True` (5 claims):

```
uv run python 6-graph_parallel_agents/run_langsmith.py
```

**3. Si va bien**, pon `TINY = False` para trabajar los 25. Lánzalo con `MAX_CONCURRENCY = 5`, al principio de `6-graph_parallel_agents/run_langsmith.py`, y después con 25.

Al terminar se abren solas dos pestañas en el navegador. Una es la [matriz de confusión](../../README_ES.md#tu-primera-evaluación), como en los demás experimentos. La otra es el gráfico de tiempos del lote, con una barra por claim: cuándo empieza, cuándo acaba y cuánto tarda. Este es un ejemplo con tiempos inventados:

![Ejemplo del gráfico de tiempos: 25 claims, 5 a la vez, en 40 segundos](../../docs/images/timeline.png)

Elige un momento cualquiera y míralo de arriba abajo: nunca cruza más de 5 barras, porque `MAX_CONCURRENCY` es 5. En cuanto acaba una, empieza la siguiente. Con `N_TIMES` mayor que 1, se abre un gráfico por repetición.

En LangSmith, el lote entero es una sola traza, llamada `Batch with 5 at once`, y su vista en cascada (*waterfall*) enseña lo mismo con cada llamada por dentro.

## Compararlo

```
uv run python compare_experiments_from_langsmith.py 3-agent_calculator 6-graph_parallel_agents
```

Espera decisiones y un coste parecidos: es el mismo agente. Lo que cambia es el tiempo. Con números inventados, para 25 claims:

| | `seconds_per_claim` | `seconds_per_run` |
| --- | --- | --- |
| De uno en uno | 8 | 200 |
| 5 a la vez | 8 | unos 40 |
| 25 a la vez | 8 | lo que tarde el más lento |

El experimento 3 no tiene `seconds_per_run`. Como va de uno en uno, es más o menos `seconds_per_claim` por el número de claims.

Para comparar 5 a la vez con 25, usa los nombres completos de los dos lanzamientos, porque los dos empiezan por `6-graph_parallel_agents`. LangSmith guarda cuántos había en el campo `max_concurrency` del experimento.

**Cómo saber si hay demasiados agentes:** mira la línea `Problems` que sale en la terminal al acabar el lote. Cuenta las respuestas 429, los claims que se volvieron a empezar y los que fallaron. Las notas `replies_429` y `retried_claims` no incluyen los claims que fallaron del todo.

- Si todo es 0, caben más.
- Si hay respuestas 429 pero ningún fallo, funciona, pero estás cerca del límite. Seguramente `seconds_per_claim` habrá subido.
- Si fallan claims, hay demasiados a la vez: baja `MAX_CONCURRENCY`.

## Qué pasa cuando algo falla: los reintentos

Hay dos capas de reintentos, una dentro de la otra. Un agente hace varias llamadas al modelo por cada claim:

| | `max_retries=5` | `RetryPolicy(max_attempts=3)` |
| --- | --- | --- |
| Qué repite | Una sola llamada al modelo | El claim entero, desde el principio |
| Quién lo hace | La librería de OpenAI | LangGraph |
| Cuándo | En cuanto falla una llamada | Cuando una llamada sigue fallando tras sus 5 reintentos |
| Cuántas veces | 5 reintentos, además del primer intento | 3 intentos en total, contando el primero |
| Dónde está | `shared/model.py`, para todos los experimentos | `graph.py`, solo en este |

**Un ejemplo.** El agente hace tres llamadas para un claim, y la tercera recibe un 429:

1. `max_retries` espera un poco y repite solo la tercera llamada. Si funciona, el agente ni se entera. Esto resuelve casi todos los casos.
2. Si sigue fallando tras 5 reintentos, el claim termina con un error. `RetryPolicy` espera alrededor de medio segundo y lo empieza otra vez desde la primera llamada.
3. Si también falla el tercer intento, el claim se apunta como fallido y los demás siguen. Sin ese paso, `give_up`, un solo claim haría perder el lote entero.

**Repetir un claim tiene dos consecuencias.** Las llamadas del intento fallido se pagan, y `llm_cost` no las incluye. Y el claim se podría decidir dos veces: aquí `record_decision` solo acepta la primera decisión. En un sistema real, asegúrate de que repetir un paso nunca pueda pagar dos veces.

## El límite de peticiones por minuto

Cada vez que un agente le pregunta algo al modelo, envía una **petición** por internet a OpenRouter, el servicio que nos da acceso a los modelos. Un solo claim necesita varias. Para que nadie lo sature, un servicio así puede aceptar solo cierto número de peticiones por minuto de cada cliente. A las que se pasan les responde con un error, **429 Too Many Requests**, que significa «vas demasiado rápido, prueba más tarde».

Hay dos formas de tratarlo, y este repo tiene las dos:

- **Antes: ir más despacio, para que el error no llegue.** Es `MAX_REQUESTS_PER_MINUTE`, en `shared/settings.py`. Es un freno nuestro, no de OpenRouter, y viene apagado (`None`). Si pones 18, el programa deja salir una petición cada 3,3 segundos, más o menos, y las demás esperan su turno.
- **Después: si el error llega de todas formas, esperar y volver a probar.** Son los reintentos del apartado anterior.

**Por qué está apagado.** Todos los agentes compartirían el freno. Es como abrir cinco cajas en un supermercado con una sola puerta, que deja entrar a un cliente cada 3,3 segundos: casi siempre hay cuatro cajas vacías. Sin él, solo te protegen los reintentos. En nuestra prueba, 25 claims a la vez no recibieron ningún 429.

**Cómo saber si te hace falta.** Mira la línea `Problems` del resumen: dice cuántas veces respondió OpenRouter con un 429, también en los claims que fallaron. Si es 0 o casi, puedes seguir sin freno. Si es alto, algo que puede pasar con una cuenta nueva, baja `MAX_CONCURRENCY` o enciende el freno con `MAX_REQUESTS_PER_MINUTE = 18`.

## Probarlo gratis

Esta prueba usa un agente inventado en lugar del modelo, y no envía nada a LangSmith:

```
uv run python 6-graph_parallel_agents/check_parallel.py --plot
```

Comprueba que nunca hay más claims a la vez que el máximo, que un claim con un 429 se vuelve a intentar y que un fallo no hace perder el lote. Todas las líneas tienen que poner `PASS`. Con `--plot` abre también el gráfico de tiempos, que queda así:

![Ejemplo del gráfico con reintentos: CLM-3 sale bien en su segundo intento y CLM-7 falla tres veces](../../docs/images/timeline_retries.png)

`CLM-3` falla una vez (amarillo) y sale bien en su segundo intento (verde). `CLM-7` falla los tres (el último, en rojo) y se apunta como fallido. El hueco entre dos barras del mismo claim es la espera antes de volver a probar.

## Lo que no hace: esperar a una persona

Este experimento no guarda sus pasos, así que no tiene `thread_id`: el lote entero es una sola ejecución. Si el programa se corta, hay que empezar de nuevo. Y no podría pararse a esperar una firma, porque un solo claim esperando dejaría el lote entero sin terminar.

Para eso, cada claim necesita su propio hilo, como en el [experimento 5](../5-graph_agent_human_approval/README_ES.md). El [experimento 7](../7-graph_parallel_agents_human_approval/README_ES.md) junta las dos cosas.
