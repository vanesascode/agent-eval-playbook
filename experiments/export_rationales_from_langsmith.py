# Exporta un CSV con, para cada claim, la respuesta del tramitador (el output esperado del dataset)
# junto a la respuesta y el rationale del agente en uno o varios experimentos de LangSmith.
#
# Dónde está cada dato en LangSmith:
#   dataset    -> examples    (inputs = el claim, outputs = decisión / pago / motivo del tramitador)
#   experiment -> root runs   (uno por example; outputs = lo que devolvió el target: decision, payout, rationale...)
# Cada run apunta a su example con run.reference_example_id, y así los emparejamos.
#
# Está en la carpeta experiments/ (fuera de cada experimento) porque sirve para cualquier experimento, presente o futuro, de cualquier carpeta.
# Los experimentos tienen que compartir dataset (DATASET en common.py).
#
# Uso (desde experiments/):  uv run python export_rationales_from_langsmith.py "Payout-tool"
#                       uv run python export_rationales_from_langsmith.py "Baseline" "Payout-tool"   (los dos, lado a lado)
# Cada argumento puede ser un prefijo ("Payout-tool", coge la ejecución más reciente) o el nombre
# completo ("Payout-tool-b0b83a5a", fija esa ejecución). Sin argumentos, lista los experimentos que hay.
# El CSV se guarda en esta carpeta (experiments/), con los nombres pedidos en el suyo: rationales_Baseline_vs_Payout-tool.csv

import asyncio
import datetime
import re
import sys
import uuid
from pathlib import Path

import pandas as pd
from langsmith import Client

# La puntuación (is_right, mistake_cost) vive de momento en la carpeta del último experimento. Los nombres de
# carpeta empiezan por un número y no se pueden importar como paquete, así que se añade al path de búsqueda.
sys.path.insert(0, str(Path(__file__).parent / "2-agent_2_tools"))

from common import DATASET, is_right, mistake_cost

client = Client()  # lee LANGSMITH_API_KEY del entorno

# El servidor rechaza consultas que abarquen más de 401 días, así que solo miramos hasta aquí hacia atrás.
SEARCH_DAYS = 90


def find_experiment(name_or_prefix):
    """The experiment with exactly that name, or else the most recent one whose name starts with it."""
    # Llamada 1 del SDK - client.list_projects: en LangSmith un experimento se guarda como "project".
    # reference_dataset_name deja solo los experimentos ejecutados sobre nuestro dataset, y name_contains
    # es un filtro amplio, así que volvemos a comprobar con startswith. Los nombres son como "Payout-tool-b0b83a5a":
    # el prefijo que dimos en client.evaluate(experiment_prefix=...) más un sufijo aleatorio.
    experiments = [
        project
        for project in client.list_projects(reference_dataset_name=DATASET, name_contains=name_or_prefix)
        if project.name.startswith(name_or_prefix)
    ]
    if not experiments:
        raise SystemExit(f"No experiment starting with '{name_or_prefix}' found in dataset {DATASET}")
    # Si lo que pasamos es el nombre completo, fija esa ejecución concreta; si es un prefijo, la más reciente.
    for project in experiments:
        if project.name == name_or_prefix:
            return project
    return max(experiments, key=lambda project: project.start_time)


async def fetch_runs(project_ids):
    """The root runs of each experiment, keyed by project id."""
    since = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=SEARCH_DAYS)
    runs_by_project = {}
    for project_id in project_ids:
        # Llamada 2 del SDK - client.runs.query: la consulta de runs actual y pública (client.list_runs está deprecada).
        # Es asíncrona: devuelve un paginador que se recorre con "async for".
        # is_root=True: solo el run de más arriba de cada example (el target), no las llamadas internas al LLM ni a las tools.
        # selects: los únicos campos que le pedimos al servidor; "NAME" y "RUN_TYPE" los exige el esquema Run.
        # min_start_time: obligatorio para el servidor, con un tope de 401 días hacia atrás.
        runs_by_project[project_id] = [
            run
            async for run in client.runs.query(
                project_ids=[project_id],
                is_root=True,
                selects=["ID", "NAME", "RUN_TYPE", "REFERENCE_EXAMPLE_ID", "OUTPUTS", "ERROR", "START_TIME", "END_TIME"],
                min_start_time=since,
            )
        ]
    return runs_by_project


def experiment_answers(runs, examples_by_id):
    """The agent's answer to each claim in one experiment, keyed by claim id."""
    answers = {}
    for run in runs:
        # reference_example_id llega como texto; los examples están indexados por UUID.
        example = examples_by_id.get(uuid.UUID(str(run.reference_example_id)))
        if example is None:
            continue
        outputs = run.outputs or {}
        # Un run que se cayó (por ejemplo por el límite 429 de OpenRouter) tiene run.error y no trae
        # decision en sus outputs, así que guardamos el motivo en vez de la respuesta.
        if run.error or "decision" not in outputs:
            answers[example.metadata["claim_id"]] = {"error": str(run.error or "no decision recorded")}
        else:
            answers[example.metadata["claim_id"]] = outputs
    return answers


def build_table(prefixes):
    """One row per claim: the handler's answer, then the answer of each experiment beside it."""
    # Llamada 3 del SDK - client.list_examples: todos los examples del dataset. Cada uno lleva la respuesta
    # del tramitador en example.outputs y nuestro claim_id en example.metadata (puesto por upload_dataset).
    examples = list(client.list_examples(dataset_name=DATASET))
    examples_by_id = {example.id: example for example in examples}

    rows = {
        example.metadata["claim_id"]: {
            "claim_id": example.metadata["claim_id"],
            "handler_decision": example.outputs["decision"],
            "handler_payout": example.outputs["payout"],
            "handler_reason": example.outputs["reason"],
        }
        for example in examples
    }
    expected_by_claim = {example.metadata["claim_id"]: example.outputs for example in examples}

    experiments = {}
    for prefix in prefixes:
        experiments[prefix] = find_experiment(prefix)
        print(f"{prefix}: using experiment {experiments[prefix].name}")

    # Un solo asyncio.run para todas las consultas: el cliente asíncrono queda ligado al bucle que lo usa por primera vez.
    runs_by_project = asyncio.run(fetch_runs([str(experiment.id) for experiment in experiments.values()]))

    run_claims = set()
    for prefix, experiment in experiments.items():
        # Prefijo de las columnas del CSV; con el nombre completo incluye el sufijo, así dos ejecuciones no se pisan.
        label = prefix.lower().replace(" ", "_").replace("-", "_")
        for claim_id, answer in experiment_answers(runs_by_project[str(experiment.id)], examples_by_id).items():
            expected = expected_by_claim[claim_id]
            run_claims.add(claim_id)
            if "error" in answer:
                rows[claim_id][f"{label}_error"] = answer["error"][:200]
                continue
            rows[claim_id].update({
                f"{label}_decision": answer["decision"],
                f"{label}_payout": answer["payout"],
                # Las mismas funciones de puntuación que el experimento, para que el CSV coincida con los números de LangSmith.
                f"{label}_right": is_right(answer, expected),
                f"{label}_mistake_cost": mistake_cost(answer, expected),
                f"{label}_rationale": answer["rationale"],
            })
    # Solo los claims que algún experimento ejecutó (con TINY = True son 5 de 25).
    return pd.DataFrame([row for claim_id, row in rows.items() if claim_id in run_claims]).sort_values("claim_id")


if __name__ == "__main__":
    names = sys.argv[1:]
    if not names:
        available = sorted({project.name for project in client.list_projects(reference_dataset_name=DATASET)})
        raise SystemExit('Pass at least one experiment name, for example: "Payout-tool"\nExperiments in the dataset:\n  ' + "\n  ".join(available))
    table = build_table(names)
    output = Path(__file__).parent / (re.sub(r"[^\w.-]", "_", "rationales_" + "_vs_".join(names)) + ".csv")
    # utf-8-sig añade una marca (BOM) para que Excel abra bien los acentos y los símbolos.
    table.to_csv(output, index=False, encoding="utf-8-sig")
    print(f"{len(table)} claims written to {output}")
