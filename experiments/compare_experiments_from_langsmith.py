# Muestra en una tabla las métricas de varios experimentos de LangSmith, uno por fila.
# Es el equivalente a la tabla del cuaderno (pd.DataFrame([average_scores(...), ...]).round(3)),
# pero leyendo los resultados de LangSmith, porque cada experimento se ejecuta en un script distinto.
#
# Está en la carpeta experiments/ (fuera de cada experimento) porque sirve para cualquier experimento, presente o futuro, de cualquier carpeta.
# Solo se comparan experimentos lanzados con el mismo dataset. Con --dataset se elige cuál (harder o even-harder);
# sin él, DEFAULT_DATASET de model_effort_times_variables.py. Vale también con --models.
#
# Uso (desde experiments/):  uv run python compare_experiments_from_langsmith.py 1-agent_1_tool 2-agent_2_tools
# Cada argumento es la carpeta de un experimento, sola o con el modelo y el nivel (coge la ejecución más reciente),
# o el nombre completo, como en export_rationales_from_langsmith.py.
#
# Uso con --models:     uv run python compare_experiments_from_langsmith.py --models
# Una fila por combinación de experimento, modelo y razonamiento. Salen dos tablas en la terminal (accuracy, cost_of_mistakes
# y speed con una columna por repetición y otra de media; luego decision_acc y recall igual, y el resto de métricas) y
# se guarda models_table_<dataset>.csv, en esta carpeta, con todas las columnas como números.
# technique es LLM (una sola llamada al modelo) o Agent (modelo con tools en un bucle); experiment es la carpeta del experimento.
# Lee los metadatos que cada experimento guarda al lanzarse (model, reasoning, technique, batch), coge el último
# lanzamiento de cada combinación y promedia sus N_TIMES repeticiones. No hace falta pasar nombres.

import asyncio
import sys
from pathlib import Path

import pandas as pd

# La puntuación (run_scores, score_table) vive de momento en la carpeta del último experimento. Los nombres
# de carpeta empiezan por un número y no se pueden importar como paquete, así que se añade la carpeta al
# path de búsqueda de módulos. Las funciones de LangSmith están en export_rationales_from_langsmith.py, en esta misma carpeta.
sys.path.insert(0, str(Path(__file__).parent / "3-agent_3_tools_rag"))

from claims_dataset import DATASET_KEY
from common import run_scores, score_table
from model_effort_times_variables import MODELS
from export_rationales_from_langsmith import (
    DATASET,
    client,
    experiment_answers,
    fetch_runs,
    find_experiment,
    folder_of,
    names_from_command_line,
)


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


def launch_numbers(projects, runs_by_project, examples_by_id, expected_by_claim):
    """The numbers of each repetition (one experiment each) of one launch: counts, mistakes, seconds a claim, and the averaged metrics."""
    repetitions, failed = [], 0
    for project in sorted(projects, key=lambda project: project.start_time):
        runs = runs_by_project[str(project.id)]
        answers = experiment_answers(runs, examples_by_id)
        failed += sum("error" in answer for answer in answers.values())
        pairs = [(claim_id, answer, expected_by_claim[claim_id]) for claim_id, answer in answers.items() if "error" not in answer]
        if not pairs:
            # Todas las llamadas de este experimento fallaron: no hay nada que puntuar.
            continue
        table = score_table(pairs)
        # Los segundos que tardó cada claim, sin la espera del límite de peticiones (los guarda decide). Los experimentos
        # anteriores no los guardaron: se usa lo que duró el run en LangSmith.
        seconds = [answer["seconds"] for answer in answers.values() if "seconds" in answer]
        if not seconds:
            seconds = [(run.end_time - run.start_time).total_seconds() for run in runs if run.start_time and run.end_time]
        approvals = table["handler"] == "approve"
        repetitions.append({
            "claims": len(table),  # claims that answered: fewer than the dataset's when some failed
            "right": int(table["right"].sum()),
            "decisions_right": int((table["agent"] == table["handler"]).sum()),
            "handler_approvals": int(approvals.sum()),
            "approvals_found": int((approvals & (table["agent"] == "approve")).sum()),
            "mistakes": float(table["mistake_cost"].sum()),
            "speed": sum(seconds) / len(seconds) if seconds else None,
            "format_errors": sum(answer.get("format_errors", 0) for answer in answers.values() if "error" not in answer),  # respuestas inutilizables que hubo que repetir
            "scores": run_scores(table),
        })
    return repetitions, failed


def models_tables():
    """The comparison of models. Returns (table 1, table 2, table for the CSV): one row per experiment + model + reasoning, from its latest launch.

    Table 1: accuracy, cost_of_mistakes and speed, one column for each repetition (N_TIMES) and one for the average.
    Table 2: decision accuracy and recall, the same way, then the metrics that are only an average.
    The CSV has all the columns, as numbers: Excel would take "8/14" for a date.
    """
    examples = list(client.list_examples(dataset_name=DATASET))
    examples_by_id = {example.id: example for example in examples}
    expected_by_claim = {example.metadata["claim_id"]: example.outputs for example in examples}

    # Cada experimento guarda su metadata (la que se pasó en client.evaluate(metadata=...)) en project.extra["metadata"].
    # Los experimentos de un mismo lanzamiento (N_TIMES) comparten el valor "batch".
    launches = {}
    for project in client.list_projects(reference_dataset_name=DATASET):
        meta = (project.extra or {}).get("metadata", {})
        if "technique" not in meta:
            continue  # experimentos anteriores a esta tabla, sin metadatos
        # kind: LLM (una llamada al modelo) o Agent (modelo con tools en un bucle). Los experimentos anteriores no lo guardaron: se deduce del nombre.
        kind = meta.get("kind") or ("Agent" if meta["technique"].startswith("Agent") else "LLM")
        key = (kind, folder_of(project.name, meta["model"], meta["reasoning"]), meta["model"], meta["reasoning"])
        launches.setdefault(key, {}).setdefault(meta["batch"], []).append(project)
    if not launches:
        raise SystemExit("No experiments with metadata yet: run one of the run_langsmith.py scripts first")
    latest = {key: batches[max(batches)] for key, batches in launches.items()}

    project_ids = [str(project.id) for projects in latest.values() for project in projects]
    runs_by_project = asyncio.run(fetch_runs(project_ids))

    # Las filas salen en el orden de MODELS (none, low, medium, high), no en orden alfabético. Un modelo que ya no está en la lista, al final.
    order = {(entry["model"], entry["effort"]): position for position, entry in enumerate(MODELS)}
    def row_order(key):
        kind, experiment, model, reasoning = key
        return (experiment, kind, order.get((model, reasoning), len(MODELS)), model, reasoning)

    results = {
        key: launch_numbers(latest[key], runs_by_project, examples_by_id, expected_by_claim)
        for key in sorted(latest, key=row_order)
    }
    n_runs = max(len(repetitions) for repetitions, _ in results.values())  # N_TIMES; a launch with fewer gets "-"

    def per_run(rows, name, values, fmt, avg_fmt):
        """Adds the columns name_run1 ... name_runN and name_avg to a row."""
        for i in range(n_runs):
            rows[f"{name}_run{i + 1}"] = fmt(values[i]) if i < len(values) and values[i] is not None else "-"
        known = [value for value in values if value is not None]
        rows[f"{name}_avg"] = avg_fmt(sum(known) / len(known)) if known else "-"

    first, second, csv = [], [], []
    for (kind, experiment, model, reasoning), (repetitions, failed) in results.items():
        if not repetitions:
            # Ninguna repetición tiene respuestas que puntuar (p. ej. el modelo no admite ese nivel): no hay fila que mostrar.
            print(f"(left out: {model} / {reasoning} has no answers to score, {failed} claims failed)")
            continue
        ident = {"LLM": model, "reasoning": reasoning}
        column = lambda name: [repetition[name] for repetition in repetitions]  # noqa: E731
        claims = column("claims")
        right_counts = [f"{r}/{c}" for r, c in zip(column("right"), claims)]
        decision_counts = [f"{r}/{c}" for r, c in zip(column("decisions_right"), claims)]
        recall_counts = [f"{r}/{c}" for r, c in zip(column("approvals_found"), column("handler_approvals"))]
        avg_claims = sum(claims) / len(claims)
        avg_approvals = sum(column("handler_approvals")) / len(repetitions)
        mean = pd.DataFrame([repetition["scores"] for repetition in repetitions]).mean()

        row1 = {**ident, "technique": kind, "experiment": experiment}
        for i in range(n_runs):
            row1[f"accuracy_run{i + 1}"] = right_counts[i] if i < len(repetitions) else "-"
        row1["accuracy_avg"] = f"{sum(column('right')) / len(repetitions):.1f}/{avg_claims:.0f}"
        per_run(row1, "mistakes", column("mistakes"), lambda v: f"${v:,.0f}", lambda v: f"${v:,.0f}")
        per_run(row1, "speed", column("speed"), lambda v: f"{v:.1f}s", lambda v: f"{v:.1f}s")
        first.append(row1)

        row2 = dict(ident)
        for i in range(n_runs):
            row2[f"decision_acc_run{i + 1}"] = decision_counts[i] if i < len(repetitions) else "-"
        row2["decision_acc_avg"] = f"{sum(column('decisions_right')) / len(repetitions):.1f}/{avg_claims:.0f}"
        for i in range(n_runs):
            row2[f"recall_run{i + 1}"] = recall_counts[i] if i < len(repetitions) else "-"
        row2["recall_avg"] = f"{sum(column('approvals_found')) / len(repetitions):.1f}/{avg_approvals:.0f}"
        row2.update({
            "precision": round(mean["precision"], 3),
            "kappa": round(mean["kappa"], 3),
            "straight_through": round(mean["straight_through"], 3),
            "found_fact": round(mean["found_fact"], 3) if "found_fact" in mean else "-",
            "llm_cost": round(mean["llm_cost"], 4),
            "format_errors": sum(column("format_errors")),
            "failed": failed,
        })
        second.append(row2)

        # CSV: the same columns, as numbers. claims and handler_approvals are the denominators of the counts.
        row3 = {**ident, "technique": kind, "experiment": experiment, "claims": round(avg_claims, 1), "handler_approvals": round(avg_approvals, 1)}
        for name, key, ndigits in [("accuracy", "right", 1), ("mistakes", "mistakes", 0), ("speed", "speed", 1), ("decision_acc", "decisions_right", 1), ("recall", "approvals_found", 1)]:
            values = column(key)
            for i in range(n_runs):
                row3[f"{name}_run{i + 1}"] = round(values[i], ndigits) if i < len(values) and values[i] is not None else None
            known = [value for value in values if value is not None]
            row3[f"{name}_avg"] = round(sum(known) / len(known), ndigits) if known else None
        row3.update({
            "precision": round(mean["precision"], 3),
            "kappa": round(mean["kappa"], 3),
            "straight_through": round(mean["straight_through"], 3),
            "found_fact": round(mean["found_fact"], 3) if "found_fact" in mean else None,
            "llm_cost": round(mean["llm_cost"], 4),
            "format_errors": sum(column("format_errors")),
            "runs": len(repetitions),
            "failed": failed,
        })
        csv.append(row3)
    return pd.DataFrame(first), pd.DataFrame(second), pd.DataFrame(csv)


if __name__ == "__main__":
    names = names_from_command_line()  # --dataset is not here: claims_dataset.py has already taken it out
    print(f"Dataset: {DATASET}")
    if names == ["--models"]:
        first, second, csv = models_tables()
        print("Latest launch of each combination, one column for each repetition and one for the average (avg). speed is seconds a claim; llm_cost is what the whole queue costs once.\n")
        print(first.to_string())
        print("\ndecision_acc: decisions right (out of the claims). recall: the handler's approvals the model also approved (out of the handler's approvals).")
        print("format_errors: unusable replies (bad JSON...) that had to be asked again, summed over the repetitions. failed: claims with no usable answer after 3 tries; they are not scored.")
        print("found_fact: how often the agent's searches brought back the fact the claim needed (- when the agent has no memory or no claim needs a fact).\n")
        print(second.to_string())
        output = Path(__file__).parent / f"models_table_{DATASET_KEY}.csv"
        try:
            csv.to_csv(output, index=False, encoding="utf-8-sig")  # utf-8-sig: Excel opens it with the right accents
        except PermissionError:
            raise SystemExit(f"Could not write {output}: close it in Excel and run the command again")
        print(f"\nAll the columns, as numbers, saved in {output}")
        raise SystemExit
    if len(names) < 2:
        raise SystemExit('Pass at least two experiment names, for example: 1-agent_1_tool 2-agent_2_tools, or --models')
    print(compare(names).to_string())
