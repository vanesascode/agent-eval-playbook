# Lanza el mismo experimento con varios modelos y niveles de razonamiento, uno detrás de otro.
# Cada combinación sale como un experimento más en LangSmith (con N_TIMES repeticiones), y la tabla se ve con:
#   uv run python compare_experiments_from_langsmith.py --models
#
# Uso (desde experiments/):  uv run python run_experiment_with_various_models.py 0-llm_call
#                       uv run python run_experiment_with_various_models.py 2-agent_2_tools
# El argumento es la carpeta del experimento. Se corre su run_langsmith.py.
#
# Se lanzan de uno en uno, no a la vez, para no chocar con los límites de peticiones de la API.
# Los modelos y niveles de razonamiento están en model_effort_times_variables.py, en esta misma carpeta:
# se lanza el experimento una vez por cada entrada de MODELS. Para probar otro, añade una entrada allí.

import os
import subprocess
import sys
from pathlib import Path

from model_effort_times_variables import MODELS

SCRIPT = "run_langsmith.py"


def run_all(folder):
    folder = Path(__file__).parent / folder
    script = folder / SCRIPT
    if not script.exists():
        raise SystemExit(f"No {SCRIPT} found in {folder}")

    for entry in MODELS:
        model, reasoning = entry["model"], entry["effort"]
        # El experimento busca el modelo y el razonamiento en MODELS. El coste lo da OpenRouter, no hay precios que pasar.
        env = {
            **os.environ,
            "MODEL": model,
            "REASONING_EFFORT": reasoning,
            "NO_PLOTS": "1",  # no abrir una pestaña del navegador con la matriz de confusión en cada lanzamiento
        }
        print(f"\n=== {folder.name}: {model} at {reasoning} ===", flush=True)
        # check=False: si una combinación falla (por ejemplo, un esfuerzo que el modelo no admite), se sigue con las demás.
        result = subprocess.run([sys.executable, script.name], cwd=folder, env=env)
        if result.returncode != 0:
            print(f"!! {model} at {reasoning} failed (exit code {result.returncode}), going on with the next one", flush=True)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Pass the experiment folder, for example: uv run python run_experiment_with_various_models.py 0-llm_call")
    run_all(sys.argv[1])
