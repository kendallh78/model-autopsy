# Model Autopsy

Model Autopsy investigates unexpected decisions in a support-ticket routing pipeline. In Databricks, an LLM extracts an issue ID from each synthetic ticket. A preprocessing step prepares the ID and a classifier estimates whether the ticket can be handled automatically. A routing error is a disagreement with the dataset’s simulated outcome.

[Open the interactive case study](https://kendallh78.github.io/model-autopsy/site/)

## What the experiments showed

- **Prompt and ticket mix.** On 200 reviewed synthetic tickets, the original prompt matched 195 reference labels and the updated prompt matched 193. With the updated prompt fixed, weighting performance tickets three times raised measured routing error from 22.50% to 24.18%. The paired 95% interval for that change was −1.45 to +5.01 percentage points.
- **Broken handoff.** A formatting defect raised routing errors from 45 to 64 on the same 200 tickets. Restoring preprocessing recovered all 23 changed recommendations and returned the error count to 45.
- **Competing changes.** In one controlled case, the preprocessing change added 19 net errors and the extraction change removed one. The joint change added 18. A different case had three tickets affected by both stages, and a case with a missing replay returned inconclusive.

## Reproduce the diagnosis locally

From the repository root, run:

```sh
python3 -m unittest discover -s tests -v
```

The tests use Python’s standard library. They rerun the [diagnostic engine](databricks/diagnose_preprocessing.py) on saved ticket-level traces for six cases and compare the results with the recorded Databricks findings and impact counts. The fixture includes only the fields the diagnostic reads. A separate, constructed test verifies that an incorrect issue ID can pass taxonomy validation and still be detected when restoring the original preprocessing recovers the route.

## Databricks and MLflow

The [prompt comparison](databricks/databricks_prompt_comparison.py) calls the LLM in Databricks and logs ticket-level predictions. The [routing replay](databricks/databricks_clear_replay.py) uses Spark to select the deterministic cohort and rebuilds the classifier with [pilot.py](databricks/pilot.py). The classifier pools observed automation rates from the training data and uses issue type and available ticket metadata. The [pipeline investigation](databricks/databricks_preprocessing_investigation.py) builds matched reference, incident, and restoration traces before calling the diagnostic engine.

The notebooks expect the project’s Unity Catalog volume, reviewed evaluation worksheets, and access to the source MLflow artifacts in the original workspace. The local test above is the standalone reproduction path. The run IDs below identify the saved evidence in that workspace.

| Experiment | MLflow run |
| --- | --- |
| Routing replay | `b14382fedac04314b4ebd60038860f5c` |
| Broken handoff | `c3eeb02a0aaf4655909f8ed62a39a7b3` |
| Competing changes | `59eb3b4f59434f0c953c6fb9fa8ed138` |

The browser recomputes the prompt-and-mix comparison from saved predictions and displays saved pipeline replay results. The scenarios are controlled, the outcomes are synthetic, and the ticket-mix change is a reweighting experiment. The newer held-out benchmark is implemented in the pipeline notebook and still needs a verified Databricks run.

Source data comes from the [synthetic support-ticket dataset](https://huggingface.co/datasets/s2pidape/support-ticket-dataset), licensed under CC BY 4.0.
