# agent-eval-playbook

Repo de referencia para evaluar agentes de IA. Cada experimento es una carpeta con un agente, un dataset con las respuestas de un humano y unas métricas, y se puede repetir y comparar con los demás.

Caso actual: un agente de reclamaciones de seguro de viaje. Decide cada claim con `approve`, `decline` o `refer`, y se compara con lo que decidió el tramitador humano. Cada experimento está hecho con **LangSmith** y con **Langfuse**.

## Estructura

```
data/                       claims, decisiones de los tramitadores, pólizas
experiments/
  0-llm_call/               una sola llamada al modelo, sin agente ni tools
  1-agent_1_tool/           agente con la tool record_decision (el baseline)
  2-agent_2_tools/          además, la tool calculate_payout (calculadora)
  model_effort_times_variables.py             modelos, TINY y N_TIMES (los ajustes, en un solo sitio)
  run_experiment_with_various_models.py     lanza un experimento con varios modelos
  compare_experiments_from_langsmith.py                    tabla comparativa
  export_rationales_from_langsmith.py                      CSV con los rationales
```

Las tres carpetas tienen los mismos ficheros: `common.py` (lo compartido), `run_langsmith.py` y `run_langfuse.py` (lo que se lanza).

## Empezar

1. `cp .env.example .env` y rellena `OPENROUTER_API_KEY` (con saldo en openrouter.ai) y `LANGSMITH_API_KEY` (o las `LANGFUSE_*`).
2. `uv sync`

Todos los comandos siguientes se lanzan desde la carpeta `experiments/`, salvo los de la sección «Correr un experimento».

## Elegir modelo

Los ajustes están en `experiments/model_effort_times_variables.py`: `TINY = True` usa solo 5 claims (barato, para probar), y `N_TIMES` es cuántas veces se repite el experimento.

`MAX_REQUESTS_PER_MINUTE = 18` hace que los experimentos esperen entre llamadas, porque OpenRouter limita las cuentas nuevas a 20 peticiones por minuto y modelo (si no, responde con un error `429`). Con ese límite una llamada tarda unos 3 segundos como mínimo y el barrido es más lento. Con `None` no espera. La columna `speed` **no cuenta esa espera**: mide solo lo que tarda el modelo.

El modelo y el nivel de razonamiento se escriben una sola vez, en la lista `MODELS` de ese mismo fichero:

- Un experimento lanzado solo usa la **primera** entrada.
- Para probar otro modelo, añade una entrada con su nombre en OpenRouter (`proveedor/modelo`). No hay precios que escribir: OpenRouter da el coste exacto de cada respuesta.

## Correr un experimento

Un experimento, con el modelo de la primera entrada de `MODELS`. Se lanza desde la carpeta del experimento, con **LangSmith** o con **Langfuse**:

```
cd experiments/0-llm_call        # una sola llamada al modelo (nombre en LangSmith: Single-call-<modelo>-<nivel>)
uv run python run_langsmith.py
uv run python run_langfuse.py

cd experiments/1-agent_1_tool    # agente con record_decision (nombre: Baseline-<modelo>-<nivel>)
uv run python run_langsmith.py
uv run python run_langfuse.py

cd experiments/2-agent_2_tools   # agente con calculate_payout (nombre: Payout-tool-<modelo>-<nivel>)
uv run python run_langsmith.py
uv run python run_langfuse.py
```

Para correr **uno solo con otro modelo** de `MODELS` (tiene que estar en la lista), pon su nombre y nivel en variables de entorno antes del comando:

```
# PowerShell
$env:MODEL="meta/muse-ember"; $env:REASONING_EFFORT="high"; uv run python run_langsmith.py

# bash
MODEL=meta/muse-ember REASONING_EFFORT=high uv run python run_langsmith.py
```

El nombre del experimento lleva siempre el modelo y el nivel, por ejemplo `Single-call-meta-muse-ember-high` (LangSmith añade al final un sufijo aleatorio). Así los distingues de un vistazo en la plataforma. Si no está en la lista, el script se detiene y te lo dice. Añade `NO_PLOTS=1` (`$env:NO_PLOTS="1"` en PowerShell) para que no abra el navegador con la matriz de confusión.

## Comparar modelos

Lanza un experimento con **todos** los modelos de `MODELS`, uno detrás de otro, y luego saca la tabla. Se lanza desde `experiments/`, con la carpeta como argumento (solo LangSmith):

```
cd experiments
uv run python run_experiment_with_various_models.py 0-llm_call
uv run python run_experiment_with_various_models.py 1-agent_1_tool
uv run python run_experiment_with_various_models.py 2-agent_2_tools

uv run python compare_experiments_from_langsmith.py --models
```

Sin la carpeta, el primer comando solo imprime cómo usarlo. La tabla se lanza con `--models`, y solo después de haber lanzado alguno de los experimentos.

Salen dos tablas en la terminal, una fila por combinación (la media de las `N_TIMES` repeticiones del último lanzamiento):

1. `accuracy`, `mistakes` (cost_of_mistakes) y `speed`, con una columna por repetición (`19/25`) y una de media (`_avg`).
2. `decision_acc` y `recall` igual, y después `precision`, `kappa`, `straight_through`, `llm_cost`, `format_errors` y `failed`.

`format_errors` cuenta las veces que el modelo contestó con un formato inutilizable (por ejemplo, el JSON repetido dos veces) y hubo que volver a preguntarle, sumadas en todas las repeticiones. Si tras 3 intentos sigue sin contestar bien, ese claim sale en `failed`: no se puntúa y no se disfraza de `refer`.

Además guarda **`experiments/models_table.csv`** con todas las columnas como números (Excel confundiría `8/14` con una fecha), más `claims` y `handler_approvals`, que son los denominadores. Ciérralo en Excel antes de repetir el comando.

## Comparar experimentos

Compara dos o más experimentos por su nombre. Si es un prefijo (`Baseline`) coge la ejecución más reciente **de cualquier modelo**; para fijar el modelo, usa el prefijo con modelo y nivel (`Baseline-openai-gpt-6-luna-none`); si es el nombre completo (`Baseline-openai-gpt-6-luna-none-d703e8ea`), usa justo esa:

```
cd experiments
uv run python compare_experiments_from_langsmith.py "Baseline" "Payout-tool"                       # dos, por prefijo
uv run python compare_experiments_from_langsmith.py "Single-call" "Baseline" "Payout-tool"         # los tres
uv run python compare_experiments_from_langsmith.py "Baseline-d703e8ea" "Payout-tool-b0b83a5a"     # ejecuciones concretas
uv run python compare_experiments_from_langsmith.py "Single-call-openai-gpt-6-luna-none" "Single-call-meta-muse-ember-none"   # el mismo experimento con otro modelo
uv run python compare_experiments_from_langsmith.py --models                                       # todos los modelos (ver arriba)
```

Pide como mínimo dos nombres, salvo con `--models`. Puntúa solo los claims que respondieron todos los experimentos, y de cada nombre usa una sola ejecución (la más reciente, si es un prefijo).

## Ver los rationales

Un CSV con, para cada claim, la decisión del tramitador junto a la del agente y su razonamiento:

```
cd experiments
uv run python export_rationales_from_langsmith.py "Payout-tool"                              # un experimento
uv run python export_rationales_from_langsmith.py "Baseline" "Payout-tool"                   # varios, lado a lado
uv run python export_rationales_from_langsmith.py "Single-call" "Baseline" "Payout-tool"     # los tres
uv run python export_rationales_from_langsmith.py "Payout-tool-b0b83a5a"                     # una ejecución concreta
uv run python export_rationales_from_langsmith.py "Single-call-meta-muse-ember-low"              # con un modelo y nivel concretos
uv run python export_rationales_from_langsmith.py                                            # lista los experimentos que hay
```

El CSV se guarda en `experiments/` con los nombres pedidos en el suyo (`rationales_Baseline_vs_Payout-tool.csv`). Ciérralo en Excel antes de repetir el comando.

## Método

1. **Llamada única (`0-`)**: prueba de concepto y cribado barato de modelos. Se elige uno razonable.
2. **Añadir complejidad, una cosa por paso (`1-`, `2-`...)** con el modelo **fijo**, comparando cada paso con el anterior.
3. **Barrido de modelos al final**, con la mejor arquitectura, para decidir coste frente a precisión.

## Añadir un experimento

1. Crea `experiments/N-nombre/` con `common.py`, `run_langsmith.py` y `run_langfuse.py`, como las demás.
2. Usa el mismo `DATASET`, y el nombre del experimento con `experiment_name("Mi-experimento")`, sin espacios.
3. Compara con `compare_experiments_from_langsmith.py`.

Lo aprendido hasta ahora está en [NOTAS.md](NOTAS.md).
