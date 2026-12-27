# Revisión de código: experimento 6, varios agentes a la vez

**Qué se revisó:** `git diff ae836d6 8733afc` (f2a22d7, cambio de nombres, y 8733afc, experimento 6)
**Contra qué:** los criterios de aceptación A1-A10. No hay guía raíz, constitución, spec ni ADR en el repo.

> Las líneas y los fallos descritos son los del commit 8733afc. Cada hallazgo dice en «Estado» qué se hizo después (2026-12-27).

## 🚦 Resumen

```
🔴 HIGH: 0     🟠 MEDIUM: 3     🟡 LOW: 5     ·     Sospechas sin confirmar: 0
```

Las pruebas temporales están en `C:/Users/vanesa/AppData/Local/Temp/claude/s/054633544252/scratchpad/reviewer-tests`. No llaman a ningún modelo de pago ni a LangSmith. Se lanzan con el Python del repo.

## 1️⃣ Hallazgos y cómo probarlos

### #1 · 🟠 MEDIUM · Si fallan todas las reclamaciones, el programa se cae

**Qué pasa:** el paso `summary` solo se ejecuta si al menos una reclamación sale bien. Si fallan todas, sale `KeyError: 'summary'`.

```
fallan 4 de 5  → summary se ejecuta → bien
fallan 5 de 5  → summary no se ejecuta → KeyError
```

- 📍 **Dónde:** `experiments/6-graph_parallel_agents/graph.py:136` (la conexión) y `:145` (donde se cae)
- ⚠️ **Por qué importa:** pasa con una clave mala, con OpenRouter caído o con un modelo que no acepta ese esfuerzo. No hay resumen ni gráfico, y en LangSmith no queda el experimento con sus fallos, como sí ocurre en los demás. Incumple A8, y A4 en el caso límite.
- 🧪 **Cómo lo pruebas tú:**
    1. En `check_parallel.py`, cambia `{"CLM-3": 1, "CLM-7": 99}` por `{f"CLM-{n}": 99 for n in range(1, 11)}`.
    2. Lánzalo.

    ➜ Si falla ves: `KeyError: 'summary'`. Si está bien ves: el resumen del lote con 10 fallidas. Después la prueba dará `FAIL` y se cortará en el apartado 3, porque ya no hay respuestas que puntuar; deshaz el cambio.
- 🤖 **Prueba automática:** `t_allfail.py`. También prueba el arreglo propuesto: `summary` se ejecuta una sola vez si fallan todas, algunas o ninguna.
- 🔧 **Estado:** arreglado · `give_up` lleva él mismo a `summary`. Un lote vacío también da resumen

### #2 · 🟠 MEDIUM · Con el límite de peticiones puesto, el resumen dice que ir de una en una sería más rápido

**Qué pasa:** se comparan dos tiempos que no miden lo mismo: el del lote incluye la espera de nuestro límite y el de «una detrás de otra» no.

```
prueba (5 reclamaciones, 3 llamadas cada una, límite a escala 1:10)
5 a la vez:  5,3 s   ·   el resumen dice que de una en una serían 2,2 s
1 a la vez:  5,1 s   ·   lo que se tarda de verdad de una en una
```

- 📍 **Dónde:** `experiments/6-graph_parallel_agents/graph.py:125-126` y la línea `Time:` de `show_summary`
- ⚠️ **Por qué importa:** `MAX_REQUESTS_PER_MINUTE = 18` es el valor que trae el repo. Quien no lo quite lee lo contrario de lo que ocurre. El aviso inicial dice que se ahorra poco tiempo, pero no que esta cifra no sirva.
- 🧪 **Cómo lo pruebas tú:** no se puede a mano sin gastar, porque necesita llamadas al modelo.
- 🤖 **Prueba automática:** `t_summary.py`, primer bloque.
- 🔧 **Estado:** arreglado · si hubo esperas por el límite, el resumen lo dice y no compara los tiempos

### #3 · 🟠 MEDIUM · `seconds_per_run` no mide el lote entero si falta alguna reclamación

**Qué pasa:** se calcula solo con las reclamaciones que llegan a la tabla de notas, no con todo el lote.

```
la más lenta falla del todo:       nota 0,3 s   ·   lote real 3,1 s
25 comparadas con otras 5:         nota 0,2 s   ·   lote real 1,0 s
```

- 📍 **Dónde:** `experiments/shared/scoring.py:187-189`; las tablas llegan recortadas desde `langsmith_run.py:63-67` y `compare_experiments_from_langsmith.py:95`
- ⚠️ **Por qué importa:** el lote parece más rápido justo cuando va peor, y es la nota que mide lo que aporta el experimento 6 (A7). La guía de notas dice «the whole batch» y no avisa. En `replies_429` y `retried_claims` sí se avisa de que solo cuentan las reclamaciones contestadas.
- 🧪 **Cómo lo pruebas tú:** no se puede a mano sin lanzar el experimento de pago.
- 🤖 **Prueba automática:** `t_summary.py`, segundo y tercer bloque.
- 🔧 **Estado:** arreglado · el tiempo del lote se mide en el grafo y cada respuesta lo lleva

### #4 · 🟡 LOW · El coste del resumen no avisa de que le falta lo de los intentos fallidos

**Qué pasa:** la pantalla enseña `Cost of the model: $0.0090` después de 4 intentos fallidos y no dice que esas llamadas no están sumadas.

- 📍 **Dónde:** `experiments/6-graph_parallel_agents/graph.py:124` y la línea `Cost of the model` de `show_summary`
- ⚠️ **Por qué importa:** la cifra parece completa, y se queda más corta cuantos más fallos hay. El README sí lo explica.
- 🧪 **Cómo lo pruebas tú:**
    1. Lanza `check_parallel.py`.
    2. Mira la línea del coste en el apartado 2.

    ➜ Si falla ves: solo el coste. Si está bien ves: también un aviso de que faltan los intentos fallidos.
- 🤖 **Prueba automática:** la misma prueba gratuita.
- 🔧 **Estado:** arreglado · la línea del coste avisa de los intentos fallidos

### #5 · 🟡 LOW · `--models` no distingue 5 a la vez de 25 a la vez

**Qué pasa:** los dos lanzamientos que pide el README del experimento 6 son la misma fila. Solo sale el último, y ninguna columna dice cuántos agentes había.

- 📍 **Dónde:** `experiments/compare_experiments_from_langsmith.py:161`
- ⚠️ **Por qué importa:** se puede leer un tiempo creyendo que es del otro lanzamiento. Comparar por nombre completo sí funciona, y el README lo explica.
- 🧪 **Cómo lo pruebas tú:** hacen falta dos lanzamientos de pago del experimento 6 con distinto `MAX_CONCURRENCY`.
- 🤖 **Prueba automática:** `t_models.py`, con LangSmith sustituido: dos lanzamientos, una fila.
- 🔧 **Estado:** arreglado · columna `at_once`, y 5 y 25 a la vez son filas distintas

### #6 · 🟡 LOW · La prueba gratuita no comprueba los reintentos reales ni el fallo total

**Qué pasa:** usa `FAST_RETRY`, una copia de la política `RETRY`, y no tiene el caso del hallazgo #1.

- 📍 **Dónde:** `experiments/6-graph_parallel_agents/check_parallel.py:26`
- ⚠️ **Por qué importa:** alguien puede romper los 3 intentos de A4 y la prueba seguiría en verde.
- 🧪 **Cómo lo pruebas tú:**
    1. En `graph.py`, pon `max_attempts=1` en `RETRY`.
    2. Lanza `check_parallel.py` y después deshaz el cambio.

    ➜ Si falla ves: `10 of 10 checks passed`. Si está bien ves: algún `FAIL`.
- 🤖 **Prueba automática:** se reprodujo con esos mismos pasos en una copia ya borrada.
- 🔧 **Estado:** arreglado · la prueba parte de la política `RETRY` real y cubre el fallo total y el lote vacío (13 comprobaciones)

### #7 · 🟡 LOW · El agente del experimento 3 está copiado

**Qué pasa:** el bloque `payout_agent = create_agent(...)` es igual en los experimentos 3 y 6. Un comentario pide cambiar los dos a la vez.

- 📍 **Dónde:** `experiments/6-graph_parallel_agents/run_langsmith.py:28-32`
- ⚠️ **Por qué importa:** hoy son iguales y A3 se cumple. Si alguien cambia solo uno, la comparación deja de valer y nada avisa.
- 🧪 **Cómo lo pruebas tú:** no hay fallo que ver hoy; compara los dos ficheros.
- 🤖 **Prueba automática:** No disponible: es un riesgo de mantenimiento.
- 🔧 **Estado:** descartado por la usuaria · prefiere carpetas independientes y menos código compartido entre experimentos. Se queda el comentario que avisa

### #8 · 🟡 LOW · Importación que no se usa

**Qué pasa:** `graph.py` importa `Runtime` y no lo usa.

- 📍 **Dónde:** `experiments/6-graph_parallel_agents/graph.py:20`
- ⚠️ **Por qué importa:** es código muerto en un fichero que se lee para aprender.
- 🧪 **Cómo lo pruebas tú:** busca `Runtime` en el fichero; solo sale en la importación.
- 🤖 **Prueba automática:** No disponible: basta con esa búsqueda.
- 🔧 **Estado:** arreglado · importación quitada

## 2️⃣ Confianza

- ✅ **Verificados:** #1 a #6 reproducidos con pruebas; #7 y #8, leyendo el código.
- ❓ **Sospechas sin confirmar:** ninguna.
- 🗑️ **Descartado:**
    - Mezcla de esperas y 429 entre agentes: cada reclamación ve su propio medidor. Se probó con el agente real de `shared/agent.py` contra un servidor local, con 1 y 5 a la vez, y también en modo asíncrono.
    - Superar el máximo a la vez: con 5, el servidor local nunca vio más de 5 llamadas simultáneas.
    - Decidir dos veces al reintentar: `record_decision` rechaza la segunda decisión.
    - Que `summary` se ejecute dos veces o antes de que acaben los fallos: no ocurre.
    - Nombres antiguos o `speed` olvidados: no queda ninguno.
    - Secretos: `.env.example` solo cambia un comentario.

## 3️⃣ No revisado

- Ejecuciones reales con OpenRouter y LangSmith, y cómo se ve la traza del lote: cuestan dinero o escriben datos.
- El gráfico en el navegador: se leyó el código, pero no se abrió.
- `check_durability.py` y los experimentos 1 a 5 no se ejecutaron. Se leyó su diff, y del código compartido se probó la medición del agente (experimentos 2 y 3), no `structured_decision.py`.
- `memory.py`, `show_memory.py`, `graph.py` y `database.py` de los experimentos 4 y 5: solo se miraron los nombres y números cambiados.
- Los README en español: el del 6 se leyó entero; del principal, los títulos, los comandos y las notas de tiempo; de los del 4 y el 5, solo los comandos.
