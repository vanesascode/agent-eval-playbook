# Revisión manual: experimento 6, varios agentes a la vez

Fecha: 2026-12-27 · Revisa: la usuaria · Estado: en curso (hechas la 1 y la 4; de la 3 falta confirmar las pestañas; falta la 2)

## 1️⃣ Cómo arrancar

1. 💻 Abre una terminal en la carpeta `experiments` del repo. Todos los comandos se lanzan desde ahí.
2. 🗂️ Datos: no hay que preparar ni copiar nada.

Hay dos programas distintos, y no usan los mismos claims:

- **`check_parallel.py`** (pruebas 1 y 4) es un ensayo gratis del reparto y los reintentos. Usa 10 claims inventados, escritos en el propio fichero, y un agente falso. No mira `TINY`.
- **`run_langsmith.py`** (prueba 3) es el experimento de verdad. Usa los claims del repo, llama al modelo, que es de pago, y guarda los resultados en LangSmith. Con `TINY = True` son 5 claims, y con `False`, 25.

La prueba 2 es solo de lectura.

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

☐ ✅ bien   ☐ ❌ mal → 

### 🟢 Prueba 3 (de pago, opcional): el experimento de verdad

1. En `shared/settings.py`, comprueba que pone `TINY = True`, `N_TIMES = 1` y `MAX_REQUESTS_PER_MINUTE = None`.
2. Lanza `uv run python 6-graph_parallel_agents/run_langsmith.py`
3. Mira la terminal y las pestañas que se abren en el navegador.
4. En LangSmith, abre la traza `Batch with 5 at once`. La terminal dice en qué proyecto está.

➜ 👀 Debes ver: en la terminal, el resumen del lote con 5 claims, y después las notas. En el navegador, dos pestañas: la matriz de confusión y el gráfico de tiempos. En LangSmith, una sola traza con los 5 claims dentro.

☐ ✅ bien   ☐ ❌ mal → lanzada por la usuaria (2026-12-27). Leído en LangSmith: una traza con los 5 claims, sin fallos, sin 429 y sin reintentos; el lote tardó 6,8 s y los 5 claims suman 24,6 s. Falta confirmar las dos pestañas

## 4️⃣ Si algo falla

### 🔴 Prueba 4 (gratis): un claim que falla del todo no pierde el lote

No hay que lanzar nada: se mira en la salida de la prueba 1.

1. Busca el apartado 2, «A claim that gets a 429 once, and another that always gets it».

➜ 👀 Debes ver: `CLM-7` falla 3 veces y los demás siguen (`9 approve`). La línea `Cost of the model` avisa de que faltan 4 intentos fallidos: los 3 de `CLM-7` y el primero de `CLM-3`.

Esos 3 intentos son los de `RetryPolicy`, que vuelve a correr el claim entero (3 en total, contando el primero). La otra capa, `max_retries`, repite una sola llamada al modelo, y aquí no actúa porque el agente falso no llama a ninguno.

☑ ✅ bien   ☐ ❌ mal → comprobado en la salida que pegó la usuaria (2026-12-27)

## 5️⃣ Lo que no pudo comprobar quien lo construyó

- El experimento con OpenRouter y LangSmith de verdad: gasta dinero y crea datos. Lo cubre la prueba 3 con 5 claims. Con 25 claims o 25 a la vez, queda sin probar.
- `check_durability.py`, del experimento 5: escribe en la base de datos de Supabase y luego lo borra.
- Los experimentos 2 y 4 de principio a fin: solo se han importado.
