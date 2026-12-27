# Revisión manual: experimento 6, varios agentes a la vez

Fecha: 2026-12-27 · Revisa: la usuaria · Estado: cerrada, las 7 pruebas bien

## 1️⃣ Cómo arrancar

1. 💻 Abre una terminal en la carpeta `experiments` del repo. Todos los comandos se lanzan desde ahí.
2. 🗂️ Datos: no hay que preparar ni copiar nada.

Hay dos programas distintos, y no usan los mismos claims:

- **`check_parallel.py`** (pruebas 1 y 4) es un ensayo gratis del reparto y los reintentos. Usa 10 claims inventados, escritos en el propio fichero, y un agente falso. No mira `TINY`.
- **`run_langsmith.py`** (pruebas 3, 5 y 6) es el experimento de verdad. Usa los claims del repo, llama al modelo, que es de pago, y guarda los resultados en LangSmith. Con `TINY = True` son 5 claims, y con `False`, 25.

La prueba 2 es solo de lectura, y la 7 solo lee de LangSmith.

## 2️⃣ Ya lo comprueba `check_parallel.py` (no hace falta que lo mires línea a línea)

- Nunca hay más claims a la vez que el máximo. Lo prueba tres veces desde cero, con un máximo de 1, de 5 y de 10.
- Un claim que falla se repite, y si falla 3 veces no hace perder los demás.
- Si fallan todos, o no hay ninguno, el resumen sale igualmente.
- El tiempo del lote cuenta también los claims que fallan.
- 👀 **Lo que no ve y verás tú:** si los gráficos se entienden, si los textos están claros y cómo queda la traza en LangSmith.

## 3️⃣ Camino normal

### 🟢 Prueba 1 (gratis): el ensayo y su gráfico

1. Lanza `uv run python 6-graph_parallel_agents/check_parallel.py --plot`
2. Mira la última línea de la terminal.
3. Mira la pestaña que se abre en el navegador.

➜ 👀 Debes ver: `13 of 13 checks passed`. Los mensajes `failed` y `429` son normales, porque el agente falso falla a propósito. El gráfico es como el de `docs/images/timeline_retries.png`: `CLM-3` en amarillo y después verde, y `CLM-7` con dos barras amarillas y la última roja.

☑ ✅ bien   ☐ ❌ mal → 13 de 13, y el gráfico se abrió (2026-12-27)

### 🟢 Prueba 2 (gratis): los README

1. Abre `README_ES.md`, el de la raíz del repo, en la vista previa del editor.
2. Busca la matriz de confusión, en «Tu primera evaluación», y lee la última sección, «De dónde sale este repo».
3. Abre `experiments/6-graph_parallel_agents/README_ES.md` en la vista previa.
4. Busca los dos gráficos de tiempos, en «Lanzarlo» y en «Probarlo gratis», y lee «El límite de peticiones por minuto».

➜ 👀 Debes ver: una imagen en el primer README y dos en el segundo, todas cargadas. La explicación del límite se entiende sin conocer el repo.

☑ ✅ bien   ☐ ❌ mal → los README se ven bien (2026-12-27)

### 🟢 Prueba 3 (de pago, opcional): el experimento de verdad

1. En `shared/settings.py`, comprueba que pone `TINY = True`, `N_TIMES = 1` y `MAX_REQUESTS_PER_MINUTE = None`.
2. Lanza `uv run python 6-graph_parallel_agents/run_langsmith.py`
3. Mira la terminal y las pestañas que se abren en el navegador.
4. En LangSmith, abre la traza `Batch with 5 at once`. La terminal dice en qué proyecto está.

➜ 👀 Debes ver: en la terminal, el resumen del lote con 5 claims, y después las notas. En el navegador, dos pestañas: la matriz de confusión y el gráfico de tiempos. En LangSmith, una sola traza con los 5 claims dentro.

☑ ✅ bien   ☐ ❌ mal → lanzada por la usuaria (2026-12-27). Leído en LangSmith: una traza con los 5 claims, sin fallos, sin 429 y sin reintentos; el lote tardó 6,8 s y los 5 claims suman 24,6 s. Se abrieron las dos pestañas

## 4️⃣ Si algo falla

### 🔴 Prueba 4 (gratis): un claim que falla del todo no pierde el lote

No hay que lanzar nada: se mira en la salida de la prueba 1.

1. Busca el apartado 2, «A claim that gets a 429 once, and another that always gets it».

➜ 👀 Debes ver: `CLM-7` falla 3 veces y los demás siguen (`9 approve`). La línea `Cost of the model` avisa de que faltan 4 intentos fallidos: los 3 de `CLM-7` y el primero de `CLM-3`.

Esos 3 intentos son los de `RetryPolicy`, que vuelve a correr el claim entero (3 en total, contando el primero). La otra capa, `max_retries`, repite una sola llamada al modelo, y aquí no actúa porque el agente falso no llama a ninguno.

☑ ✅ bien   ☐ ❌ mal → comprobado en la salida que pegó la usuaria (2026-12-27)

## 5️⃣ Con los 25 claims: 5 a la vez y 25 a la vez

Las pruebas 5 y 6 son de pago: unos 0,016 $ cada una, calculado a partir de lo que costaron los 5 claims de la prueba 3. Sirven para saber si se puede ir sin límite de peticiones y cuántos agentes a la vez aguanta OpenRouter. Lánzalas una detrás de otra, no a la vez.

### 🟢 Prueba 5 (de pago): 25 claims, 5 a la vez

1. En `shared/settings.py`, pon `TINY = False`. Comprueba que siguen `N_TIMES = 1` y `MAX_REQUESTS_PER_MINUTE = None`, y guarda.
2. En `6-graph_parallel_agents/run_langsmith.py`, comprueba que pone `MAX_CONCURRENCY = 5`.
3. Lanza `uv run python 6-graph_parallel_agents/run_langsmith.py`
4. En la terminal, busca el resumen que empieza por `The batch:`

➜ 👀 Debes ver: `The batch: 25 claims, with up to 5 at once`. En el gráfico de tiempos, 25 barras, y nunca más de 5 en el mismo momento.

Apunta lo que sale en el resumen:

- `Time`, los segundos del lote: 22
- Respuestas 429: 0
- Claims empezados otra vez: 0
- Claims fallidos: 0
- Coste: 0,0119 $

☑ ✅ bien   ☐ ❌ mal → lanzada por la usuaria (2026-12-27)

### 🟢 Prueba 6 (de pago): 25 claims, los 25 a la vez

1. En `6-graph_parallel_agents/run_langsmith.py`, pon `MAX_CONCURRENCY = 25` y guarda. No cambies nada más.
2. Lanza `uv run python 6-graph_parallel_agents/run_langsmith.py`
3. En la terminal, busca el resumen que empieza por `The batch:`

➜ 👀 Debes ver: `The batch: 25 claims, with up to 25 at once`. En el gráfico, las 25 barras empiezan casi a la vez. El lote debería tardar menos que en la prueba 5.

Aquí sí pueden salir 429, reintentos o claims fallidos. No significa que el programa esté mal: es justo lo que queremos averiguar. La prueba está bien si el lote termina y sale el resumen.

Apunta lo que sale en el resumen:

- `Time`, los segundos del lote: 8
- Respuestas 429: 0
- Claims empezados otra vez: 0
- Claims fallidos: 0
- Coste: 0,0078 $

☑ ✅ bien   ☐ ❌ mal → lanzada por la usuaria (2026-12-27)

### 🟢 Prueba 7 (gratis): comparar los dos

1. Lanza `uv run python list_runs_from_langsmith.py`
2. Copia el `NAME` entero de los dos lanzamientos con `25 claims`. El de arriba es el de 25 a la vez, porque es el más reciente.
3. Compáralos, primero el de 5 a la vez y después el de 25: `uv run python compare_experiments_from_langsmith.py NAME NAME`

➜ 👀 Debes ver: tres tablas con una fila por lanzamiento (`A` y `B`; arriba dice cuál es cada uno). Fíjate en estas columnas:

- `seconds_per_run`: lo que tardó el lote. Debería bajar con 25 a la vez.
- `seconds_per_claim`: lo que tarda un claim. Debería ser parecido. Si sube mucho, OpenRouter nos está frenando.
- `replies_429` y `retried_claims`: cuanto más cerca de 0, mejor. No cuentan los claims que fallaron del todo, así que mira también lo que has apuntado del resumen.
- `accuracy`: debería ser parecida, porque es el mismo agente. Un poco de diferencia es normal: el modelo no responde siempre igual.

⚠️ **No compares el coste (`llm_cost`) de estos dos.** El de 25 a la vez salió un 34 % más barato, pero no por ir en paralelo, sino por el *prompt caching*: el proveedor guarda un rato el texto que se repite en cada llamada (las instrucciones y la póliza) y lo cobra más barato si vuelve a llegar. El de 25 a la vez se lanzó cinco minutos después y ya encontró guardado el 95 % del texto, frente al 81 % del primero. Está explicado en el README principal, en «Cuidado con el coste».

**Qué decidir con el resultado:**

- **Todo a 0 en las dos:** se puede ir con 25 a la vez y sin límite de peticiones.
- **429 con 25, pero ningún claim fallido:** funciona, pero va justo. Mejor un número intermedio, como 10.
- **Claims fallidos con 25:** son demasiados a la vez. Mejor quedarse en 5.
- **Muchos 429 ya con 5:** hace falta el límite, `MAX_REQUESTS_PER_MINUTE = 18`.

☑ ✅ bien   ☐ ❌ mal → lanzada por la usuaria (2026-12-27). Salía una sola tabla, demasiado ancha para leerla; ahora son tres más estrechas.

Resultado, con 5 a la vez y con 25 a la vez:

- `seconds_per_run`: 21,5 s y 8,3 s. Baja un 61 %.
- `seconds_per_claim`: 3,8 s y 4,4 s. Sube un poco; con un lanzamiento de cada, puede ser casualidad.
- `replies_429` y `retried_claims`: 0 en los dos, y ningún claim fallido.
- `accuracy`: 0,84 en los dos. Trabajar en paralelo no ha empeorado las decisiones.

**Al terminar:** vuelve a poner `TINY = True` en `shared/settings.py` y `MAX_CONCURRENCY = 5` en `6-graph_parallel_agents/run_langsmith.py`, para no gastar de más la próxima vez.

## 6️⃣ Lo que no pudo comprobar quien lo construyó

- El experimento con OpenRouter y LangSmith de verdad: gasta dinero y crea datos. Lo cubren las pruebas 3, 5 y 6, que lanza la usuaria.
- `check_durability.py`, del experimento 5: escribe en la base de datos de Supabase y luego lo borra.
- Los experimentos 2 y 4 de principio a fin: solo se han importado.
