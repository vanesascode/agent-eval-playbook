# Plan actual: arreglos de la revisión del experimento 6

Historia: experimento 6, varios agentes a la vez (sin incidencia en tablero) · Estado: aprobado (usuaria, 2026-12-27) · en curso

**Qué se quiere:** que el experimento 6 avise bien cuando algo falla, que sus tiempos sean fiables y que los README enseñen los gráficos que se van a abrir.

**Qué entra y qué no:**
- **Entra:** los hallazgos #1 a #6 y #8 de `review/experimento-6-revision-codigo.md`, y dibujar el gráfico después de puntuar (`review/experimento-6-revision-critica.md`, pregunta 7).
- **Entra y es nuevo:** explicar el límite de peticiones por minuto para quien llega de cero, e imágenes de ejemplo del gráfico de tiempos y de la matriz de confusión.
- **No entra:** el hallazgo #7 (agente copiado del 3). Descartado por la usuaria: prefiere menos código compartido entre experimentos. Se queda el comentario.

**Dónde:** `experiments/6-graph_parallel_agents`, `experiments/shared/scoring.py` y `score_guide.py`, `experiments/compare_experiments_from_langsmith.py`, los README y `docs/images`. Rama `parallel-agents`, sin PR.

## 1️⃣ Decisiones que son tuyas

Ninguna abierta. **Instalaciones que necesitaré:** ninguna.

## 2️⃣ Pasos (un solo tramo, un commit)

1. [x] **#1** Si fallan todas las reclamaciones, o no hay ninguna, sale el resumen igualmente.
2. [x] **#2 y #4** El resumen no compara tiempos si hubo esperas por el límite, y avisa de que el coste no cuenta los intentos fallidos.
3. [x] **#3** `seconds_per_run` mide el lote entero, aunque fallen reclamaciones o se comparen menos.
4. [x] **Gráfico** después de puntuar: si falla, las notas ya están guardadas.
5. [x] **#5** `--models` separa los lanzamientos según cuántos agentes había.
6. [x] **#6 y #8** La prueba gratuita usa la política de reintentos real y cubre el fallo total. Fuera el `import` que sobra.
7. [x] **README** en inglés y español: el límite por minuto y las imágenes.
8. [ ] 🧪 **Lo pruebas tú:** el guion de `review/experimento-6-revision-manual.md`.

## 3️⃣ Más información

- **Cómo se comprueba:** `check_parallel.py` y una pasada con un servidor local que imita a OpenRouter. Nada de pago ni de LangSmith.
- **Documentos:** revisión crítica, hecha · revisión de código, hecha · revisión manual, escrita y pendiente de que la pase la usuaria.

### Registro
- 2026-12-27: la usuaria aprueba los arreglos y descarta el #7.
- 2026-12-27: pasos 1 a 7 hechos y comprobados sin gastar.
