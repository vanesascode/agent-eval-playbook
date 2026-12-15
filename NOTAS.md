# Notas y lecciones

Lo que ha salido de los experimentos. El README solo explica cómo usar el repo; esto es lo aprendido.

## Lecciones

- **Fija un solo modelo.** `openrouter/free` elige un modelo gratuito al azar en cada petición, y con eso no se puede saber si una mejora viene del cambio o del modelo. Además, tiene un límite diario de peticiones y los claims restantes fallan con un `429`.
- **Repite y no te fíes de pocos claims.** El mismo claim puede dar importes distintos entre ejecuciones (`N_TIMES`), y con 5 claims (`TINY`) un 100 % no prueba nada.
- **`create_examples` no actualiza: falla con un `409`** si el id ya existe. Por eso `upload_dataset` lee los ids existentes y solo sube los que faltan.
- **`list_runs` está deprecado.** Para leer runs se usa `client.runs.query`, que es asíncrona.
- **El coste exacto lo da OpenRouter** en cada respuesta (`token_usage["cost"]`), y ya incluye descuentos como el de caché. Con la API de OpenAI directa habría que calcularlo a mano con una tabla de precios, y saldría algo más alto que la factura.
- **Que la decisión salga bien no prueba que el razonamiento sea bueno.** Un agente puede acertar por un argumento más débil que el del humano, y las métricas de decisión e importe no lo detectan.

## ¿Qué aporta la tool `record_decision`?

Se comparó la llamada única (`0-llm_call`) con el baseline (`1-agent_1_tool`) con `gpt-6-luna` (los números de esa tabla se calcularon con precios escritos a mano, no con el coste de OpenRouter), TINY (5 claims) y 3 repeticiones. Con tan pocos datos, todo lo que sigue son indicios y no conclusiones.

| | Llamada única | Baseline (agente + `record_decision`) |
| --- | --- | --- |
| `decision_accuracy` | 0.73 | 1.0 |
| `kappa` | 0.61 | 1.0 |
| `cost_of_mistakes` | $2,557 | $1,127 |
| `llm_cost` por repetición | $0.002 | $0.004 |

**Qué hace la tool y qué no.**

- Recoger la respuesta como argumentos con esquema no mejora la precisión: es lo mismo que la salida estructurada del experimento 0 (incluso con el mismo orden, el `rationale` antes de la `decision`).
- La regla «una decisión registrada es final» no ayuda a acertar. Solo impide que el modelo se corrija. El modelo no aprende nada entre claims.
- La regla «una aprobación necesita un pago mayor que cero» es la única que puede ayudar, porque el modelo ve el error y reintenta. Se activa pocas veces.
- **Los importes no los calcula la tool.** Los sigue calculando el modelo, y por eso falla en ambos experimentos. Quien mejora los importes es el experimento 2, con `calculate_payout`.

**Por qué el agente acierta más decisiones es una pregunta abierta.** Las causas posibles, sin comprobar:

- las dos reglas de la tool;
- el bucle: el agente trabaja en varios pasos (lee, llama a la tool, termina) y eso puede darle algo más de razonamiento;
- la frase extra del prompt del agente («Use your tools to record your decision»);
- el ruido: 5 claims con 3 repeticiones.

**Qué se vio en la llamada única.** Es más conservadora: `precision` 1.0 y `recall` 0.56. Cuando aprueba acierta, pero rechaza claims que el handler aprueba (CLM-1217, las tres veces). Un rechazo indebido pesa $1,500, y de ahí sale que `cost_of_mistakes` sea más del doble. Por qué lo rechaza no se ha mirado: habría que leer sus rationales con `export_rationales_from_langsmith.py Single-call`.

**Idea pendiente: un experimento de control.** Repetir el baseline sin las dos reglas de la tool, que solo registre lo que el modelo diga. Si el acierto no cambia, las reglas no importan y la diferencia viene del bucle o del ruido. Cuesta unos céntimos. Es el patrón general: antes de atribuir una mejora a una pieza, quitarla y ver si la mejora sigue.
