# agent-eval-playbook

Repo de referencia para evaluar agentes de IA: cada experimento es una carpeta con un agente, un dataset con las respuestas de un humano y unas métricas, y se puede repetir y comparar con los demás. Sirve para consultar cómo se montó cada pieza cuando haya que evaluar otros agentes o proyectos.

Caso actual: un agente de reclamaciones de seguro de viaje. Decide cada claim con `approve`, `decline` o `refer`, y se compara con lo que decidió el tramitador humano. Cada experimento está hecho con las dos plataformas, **LangSmith** y **Langfuse**, con la misma lógica.

## Estructura

| Carpeta               | Qué contiene                                                                                                                                                                |
| --------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `1_simple_1_tool/`    | **Experimento 1, el baseline**: el agente calcula él mismo el pago. Una sola tool (`record_decision`). Es el punto de partida y lleva comentarios propios.                  |
| `2_improved_2_tools/` | **Experimento 2, la calculadora**: el agente puede llamar además a la tool `calculate_payout` para calcular el pago. Corre solo este experimento, con el código más limpio. |
| `data/`               | Lo que leen los experimentos: claims difíciles, decisiones de los tramitadores, pólizas, `policy_wording.md` y `plans.json` (lo usa la calculadora).                        |

Dentro de cada carpeta:

- Carpeta 1: `baseline_common.py` (lo compartido: datos, agente, puntuación, informes), `baseline_experiment_langsmith.py` y `baseline_experiment_langfuse.py`.
- Carpeta 2: `common.py` (lo compartido), `payout_calculator.py` (las reglas para calcular el pago), `experiments_langsmith.py` y `experiments_langfuse.py`.
- Raíz: `export_rationales.py` y `compare_experiments.py`, herramientas para cualquier experimento (ver más abajo).

### Añadir un experimento

1. Crea la carpeta `N_nombre_del_experimento/` (el número indica el orden) con su `common.py` y los scripts de cada plataforma.
2. Usa el mismo `DATASET` y el mismo modelo que los demás, para poder compararlos. Si cambias el modelo, repite también el baseline.
3. Pon al experimento un `experiment_prefix` (LangSmith) o `name` (Langfuse) distinto, sin espacios, por ejemplo `Payout-tool`. Las herramientas de la raíz lo reciben como argumento.
4. Compara con `compare_experiments.py` y revisa los rationales con `export_rationales.py`.

## Uso

1. `cp .env.example .env` y rellena `OPENAI_API_KEY`, más `LANGSMITH_API_KEY` o las `LANGFUSE_*`, según la plataforma que vayas a usar.
2. Instala y ejecuta desde la carpeta del experimento:

```
uv sync
cd 2_improved_2_tools
uv run python experiments_langsmith.py        # o experiments_langfuse.py
```

Para el baseline, lo mismo desde `1_simple_1_tool` con `baseline_experiment_langsmith.py` (o `..._langfuse.py`).

Ajustes arriba de `common.py` / `baseline_common.py`:

- `MODEL` es el modelo del agente (ahora `gpt-6-luna`), junto con `PRICE_PER_MILLION_INPUT` y `PRICE_PER_MILLION_OUTPUT`, que se usan para calcular `llm_cost`. Si cambias de modelo, actualiza también los precios.
- `TINY = True` ejecuta solo 5 claims, para probar barato.
- `N_TIMES` repite el experimento ese número de veces (cada repetición aparece como un experimento nuevo en la plataforma).
- `DATASET` es el nombre del dataset en la plataforma. Todos los experimentos comparten el mismo, para poder compararlos.

## Lecciones que ya han salido

- **Fija un solo modelo.** `openrouter/free` elige un modelo gratuito al azar en cada petición, y con eso no se puede saber si una mejora viene del cambio o del modelo. Además, tiene un límite diario de peticiones y los claims restantes fallan con un `429`.
- **Repite y no te fíes de pocos claims.** El mismo claim puede dar importes distintos entre ejecuciones (`N_TIMES`), y con 5 claims (`TINY`) un 100 % no prueba nada.
- **`create_examples` no actualiza: falla con un `409`** si el id ya existe. Por eso `upload_dataset` lee los ids existentes y solo sube los que faltan.
- **`list_runs` está deprecado.** Para leer runs se usa `client.runs.query`, que es asíncrona.
- **El coste con la API de OpenAI hay que calcularlo** a partir de los tokens y los precios; el campo `cost` que daba OpenRouter ya no existe.
- **Que la decisión salga bien no prueba que el razonamiento sea bueno.** Un agente puede acertar por un argumento más débil que el del humano, y las métricas de decisión e importe no lo detectan.

## Exportar los rationales a CSV (`export_rationales.py`, en la raíz)

Baja de LangSmith, para cada claim, la respuesta del tramitador (decisión, pago y motivo) junto a la del agente (decisión, pago y rationale), y la guarda en un CSV para abrirlo en Excel o pasárselo a alguien. Solo lee de LangSmith; no cambia nada allí. Está en la raíz porque sirve para cualquier experimento, de cualquier carpeta, mientras compartan dataset.

```
uv run python export_rationales.py "Payout-tool"               # un experimento
uv run python export_rationales.py "Baseline" "Payout-tool"    # varios, lado a lado
uv run python export_rationales.py "Payout-tool-b0b83a5a"      # una ejecución concreta
uv run python export_rationales.py                             # sin argumentos: lista los experimentos que hay
```

- Cada argumento es el **nombre del experimento**. Si es solo el prefijo (`Payout-tool`), coge la ejecución más reciente; si es el nombre completo (con el sufijo que añade LangSmith), usa justo esa. El script imprime `using experiment ...` para que veas cuál ha elegido.
- El CSV se guarda en la raíz con los nombres pedidos en el suyo: `rationales_Payout-tool.csv`, `rationales_Baseline_vs_Payout-tool.csv`. Cada petición genera su propio fichero.
- Solo salen los claims que algún experimento ejecutó (con `TINY = True`, 5 de 25).
- Columnas por experimento: `<nombre>_decision`, `_payout`, `_right`, `_mistake_cost`, `_rationale`. Junto a ellas, `handler_decision`, `handler_payout` y `handler_reason`.
- Un claim cuyo run falló (por ejemplo, por un límite de tokens) sale con la columna `<nombre>_error` rellena y el resto vacío.
- Cierra el CSV en Excel antes de volver a ejecutar el mismo comando: Windows no deja sobrescribirlo si está abierto.
- Necesita `LANGSMITH_API_KEY` en el `.env`.

## Comparar experimentos en una tabla (`compare_experiments.py`, en la raíz)

Muestra las métricas de varios experimentos de LangSmith, uno por fila, como la tabla del cuaderno. Lee los resultados de LangSmith, así que sirve aunque cada experimento se haya ejecutado en otro script o en otro día.

```
uv run python compare_experiments.py "Baseline" "Payout-tool"
uv run python compare_experiments.py "Baseline-d703e8ea" "Payout-tool-b0b83a5a"   # ejecuciones concretas
```

Está en la raíz porque compara experimentos de cualquier carpeta; vale con que compartan dataset. Por ahora importa la puntuación (`run_scores`, `score_table`) de `2_improved_2_tools/common.py`, y las funciones de LangSmith de `export_rationales.py`.

- Los nombres se eligen igual que en `export_rationales.py`: prefijo (la ejecución más reciente) o nombre completo.
- Si un claim falló en algún experimento (por ejemplo, por un límite de tokens), se puntúan **solo los claims que respondieron todos**, para que la comparación sea justa. El script imprime cuántos son.
- Columnas: `decision_accuracy`, `accuracy`, `precision`, `recall`, `kappa`, `cost_of_mistakes`, `straight_through` y `llm_cost`, las mismas que calcula `run_scores` en `common.py`.
