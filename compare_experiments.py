# Muestra en una tabla las métricas de varios experimentos de LangSmith, uno por fila.
# Es el equivalente a la tabla del cuaderno (pd.DataFrame([average_scores(...), ...]).round(3)),
# pero leyendo los resultados de LangSmith, porque cada experimento se ejecuta en un script distinto.
#
# Está en la raíz porque sirve para cualquier experimento, presente o futuro, de cualquier carpeta.
# Los experimentos tienen que compartir dataset (DATASET en common.py) para poder compararse.
#
# Uso (desde la raíz):  uv run python compare_experiments.py "Baseline" "Payout-tool"
# Cada argumento es el nombre de un experimento: el prefijo (coge la ejecución más reciente)
# o el nombre completo, como en export_rationales.py.

import asyncio
import sys
from pathlib import Path

import pandas as pd

# La puntuación (run_scores, score_table) vive de momento en la carpeta del último experimento. Los nombres
# de carpeta empiezan por un número y no se pueden importar como paquete, así que se añade la carpeta al
# path de búsqueda de módulos. Las funciones de LangSmith están en export_rationales.py, en esta misma raíz.
sys.path.insert(0, str(Path(__file__).parent / "2_improved_2_tools"))

from common import run_scores, score_table
from export_rationales import DATASET, client, experiment_answers, fetch_runs, find_experiment


def compare(names):
    """One row of scores per experiment, computed only over the claims that every experiment answered."""
    examples = list(client.list_examples(dataset_name=DATASET))
    examples_by_id = {example.id: example for example in examples}
    expected_by_claim = {example.metadata["claim_id"]: example.outputs for example in examples}

    experiments = {name: find_experiment(name) for name in names}
    for name, experiment in experiments.items():
        print(f"{name}: using experiment {experiment.name}")
    runs_by_project = asyncio.run(fetch_runs([str(experiment.id) for experiment in experiments.values()]))

    # Un claim que falló en un experimento (por ejemplo por un límite de tokens) no tiene respuesta del agente.
    answers = {
        name: {
            claim_id: answer
            for claim_id, answer in experiment_answers(runs_by_project[str(experiment.id)], examples_by_id).items()
            if "error" not in answer
        }
        for name, experiment in experiments.items()
    }

    # Para que la comparación sea justa, todos los experimentos se puntúan sobre los mismos claims.
    shared_claims = set.intersection(*(set(by_claim) for by_claim in answers.values()))
    print(f"Scoring {len(shared_claims)} of the {len(expected_by_claim)} claims (the ones every experiment answered)\n")

    scores = {}
    for name, by_claim in answers.items():
        pairs = [(claim_id, by_claim[claim_id], expected_by_claim[claim_id]) for claim_id in sorted(shared_claims)]
        scores[name] = run_scores(score_table(pairs))
    return pd.DataFrame(scores).T.round(3)


if __name__ == "__main__":
    names = sys.argv[1:]
    if len(names) < 2:
        raise SystemExit('Pass at least two experiment names, for example: "Baseline" "Payout-tool"')
    print(compare(names).to_string())
