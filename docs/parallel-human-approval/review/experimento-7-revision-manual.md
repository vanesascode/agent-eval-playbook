# Revisión manual: experimento 7

Fecha: 2026-12-29 · Revisa: la usuaria · Estado: cerrada el 2026-12-30

Las pruebas 1 y 6 llaman al modelo. Con 5 claims, cada lote debería costar menos de 1 céntimo.

## 1️⃣ Cómo arrancar

1. 📂 En `experiments/shared/settings.py`, comprueba que están `TINY = True` y `N_TIMES = 1`.
2. 💻 Abre una terminal en la carpeta `experiments`.
3. 🗂️ `DATABASE_URL` tiene que estar en tu `.env`: es la misma del experimento 5.

En los comandos, cambia `LOTE` y `CLAIM` por los nombres que te enseñe el programa, por ejemplo `3fa9c2d1` y `CLM-1317-3fa9c2d1`.

## 2️⃣ Ya lo comprueban las pruebas automáticas (no lo repitas)

- Un claim que espera no frena a los demás, y nunca hay más a la vez que el máximo.
- Si se aprueba, se paga con el nombre de la persona. Si se rechaza, no se paga.
- Nada se paga dos veces, y si dos personas deciden a la vez vale la primera.
- Tras un fallo o un corte no se repite el trabajo guardado.
- No se puede trabajar un lote desde dos programas, ni terminarlo con otro modelo.
- Las decisiones se envían a LangSmith una sola vez, también si falló la primera.
- 👀 **Lo que las pruebas no ven y verás tú:** el modelo real, tu LangSmith de verdad, el gráfico y si los mensajes se entienden.

## 3️⃣ Camino normal

### 🟢 Prueba 1: lanzar un lote de 5

1. `uv run python 7-graph_parallel_agents_human_approval/run_langsmith.py --dataset harder`

➜ 👀 Debes ver: el nombre del lote al principio; al final, el resumen con `Waiting for a person`, las notas y el gráfico de barras en el navegador.

☑ ✅ bien (lote `9a83837d`) → Pidió más color y ver mejor los fallos: hecho el 2026-12-29.

### 🟢 Prueba 2: ver los que esperan

1. `uv run python 7-graph_parallel_agents_human_approval/review_claims.py`
2. `uv run python 7-graph_parallel_agents_human_approval/review_claims.py LOTE`

➜ 👀 Debes ver: primero tu lote en la lista; después, cada claim que espera con su importe, de más de 1.000 $, y por qué lo aprobó el agente. Si no espera ninguno, el modelo no aprobó ningún pago alto: lanza la prueba 1 con `TINY = False` (25 claims, 1 o 2 céntimos).

☑ ✅ bien → El comando para decidir salía a medias y dio `command not found`: ahora sale entero, para copiar y pegar.

### 🟢 Prueba 3: aprobar uno

1. `uv run python 7-graph_parallel_agents_human_approval/review_claims.py CLAIM --approve "Dana"`
2. Abre el experimento en LangSmith y busca ese claim.

➜ 👀 Debes ver: `approved and paid` y `Decisions noted in LangSmith: 1`. En LangSmith, la nota `person_approved` con un 1 y el comentario `Dana`.

☑ ✅ bien (lote `6224319a`) → Aprobado antes de puntuar el lote: la decisión se envió sola al reanudarlo. Vista en LangSmith.

### 🟢 Prueba 4: rechazar otro (si hay más de uno esperando)

1. `uv run python 7-graph_parallel_agents_human_approval/review_claims.py CLAIM --reject "Dana" --reason "Falta el recibo"`

➜ 👀 Debes ver: `rejected, not paid`. En LangSmith, `person_approved` con un 0 y `Dana: Falta el recibo`.

☑ ✅ bien → Se vio en LangSmith al momento.

## 4️⃣ Si algo falla

### 🔴 Prueba 5: decidir dos veces

1. Intenta decidir otra vez sobre un claim ya decidido, con otro nombre.

➜ 👀 Debes ver: `not done`, y quién lo había decidido ya.

☑ ✅ bien → Probado al revés: rechazado por una persona, y otra intenta aprobarlo.

### 🔴 Prueba 6: cortar un lote y terminarlo

1. Lanza otra vez el comando de la prueba 1.
2. Cuando salga la primera respuesta, pulsa `Ctrl+C`. Si no se para, cierra la terminal y abre otra.
3. Copia el comando con `--resume` que salió al principio y lánzalo. Si dice que otro programa trabaja el lote, espera un minuto.

➜ 👀 Debes ver: `already done` con los que ya estaban, las notas de los 5 y un aviso de que no hay notas de tiempo ni gráfico.

☑ ✅ bien → Cortado con `Ctrl+C` y terminado con `--resume`. Se mejoraron tres cosas: el mensaje al cortar, la columna `SCORED` y las decisiones del resumen, que salían a 0.

### 🔴 Prueba 7: un nombre de lote que no existe (gratis)

1. `uv run python 7-graph_parallel_agents_human_approval/run_langsmith.py --resume typo1234`

➜ 👀 Debes ver: `There is no batch typo1234`, y nada nuevo en LangSmith.

☑ ✅ bien

## 5️⃣ Lo que no se pudo comprobar

- **Que acierte igual que el 5 en menos tiempo:** hay que lanzar los dos con los mismos 25 claims. La usuaria lo deja para más adelante.
