# Model Autopsy

Model Autopsy investigates unexpected decisions in a support-ticket routing pipeline. In Databricks, an LLM extracts an issue ID from each synthetic ticket. A preprocessing step prepares the ID and a classifier estimates whether the ticket can be handled automatically. A routing error is a disagreement with the dataset’s simulated outcome.

[Open the interactive case study](https://kendallh78.github.io/model-autopsy/site/)

## One investigation, eight settings

The main investigation uses the same 200 synthetic tickets, classifier, and routing threshold throughout. It crosses two prompt versions with two preprocessing settings and two ticket mixes. The formatting defect changes valid issue IDs on Payment Gateway tickets by replacing underscores with hyphens. The performance-heavy mix counts performance complaints three times.

| AI instructions | Preprocessing | Usual mix | Performance-heavy mix |
| --- | --- | ---: | ---: |
| Original | Original | 44 / 200 (22.00%) | 60 / 244 (24.59%) |
| Updated | Original | 45 / 200 (22.50%) | 59 / 244 (24.18%) |
| Original | Formatting defect | 63 / 200 (31.50%) | 79 / 244 (32.38%) |
| Updated | Formatting defect | 64 / 200 (32.00%) | 78 / 244 (31.97%) |

The table reports weighted errors over total weight. The pipeline validation cases start from the updated prompt with original preprocessing and the usual mix (45 / 200). The main investigation uses the original prompt with original preprocessing and the usual mix (44 / 200) as its reference. It starts visitors at the simulated incident, with updated instructions, the defect, and the performance-heavy mix.

## What the replays showed

- **Prompt and ticket mix.** On 200 reviewed synthetic tickets, the original prompt matched 195 reference labels and the updated prompt matched 193. With the updated prompt fixed, weighting performance tickets three times raised measured routing error from 22.50% to 24.18%. The paired 95% interval for that change was −1.45 to +5.01 percentage points.
- **Broken handoff.** A formatting defect raised routing errors from 45 to 64 on the same 200 tickets. Restoring preprocessing recovered all 23 changed recommendations and returned the error count to 45.
- **Competing changes.** In one controlled case, the preprocessing change added 19 net errors and the extraction change removed one. The joint change added 18. A different case had three tickets affected by both stages, and a case with a missing replay returned inconclusive.

## Held-out preprocessing benchmark

A separate Databricks replay tested the diagnostic on **512 synthetic tickets** held out from classifier training and excluded from earlier development and evaluation samples. The benchmark split them into 32 disjoint cases of 16 tickets and used known issue IDs as inputs to isolate preprocessing.

| Condition | Verified outcome |
| --- | --- |
| Valid ID replaced by another valid ID | Detected in 8 of 8 cases |
| Valid ID replaced by an invalid or missing ID | Detected in 8 of 8 cases |
| Healthy preprocessing | 0 false alarms across 8 cases |
| Missing or incomplete restoration evidence | Inconclusive in all 8 cases |

The diagnostic matched all 32 expected findings. In the valid-ID substitution cases, the replacement IDs passed the taxonomy check. Restoring the original preprocessing recovered all 23 routing recommendations that changed across those eight cases. The ticket traces and findings are recorded in the MLflow artifact `preprocessing-benchmark.json`. These results describe controlled failures on synthetic tickets.

## Reproduce the diagnosis locally

From the repository root, run:

```sh
python3 databricks/verify_factorial_replay.py
python3 -m unittest discover -s tests -v
```

The verifier matches the four saved prompt × preprocessing traces by ticket ID, checks the model and feature handoff, and applies both weighting rules to export the browser’s eight comparisons. The verifier and tests use Python’s standard library. They rerun the [diagnostic engine](databricks/diagnose_preprocessing.py) on saved ticket-level traces for six cases and compare the results with the recorded Databricks findings and impact counts. The fixture includes only the fields the diagnostic reads. A separate, constructed test verifies that an incorrect issue ID can pass taxonomy validation and still be detected when restoring the original preprocessing recovers the route.

## Databricks and MLflow

The [prompt comparison](databricks/databricks_prompt_comparison.py) calls the LLM in Databricks and logs ticket-level predictions. The [routing replay](databricks/databricks_clear_replay.py) uses Spark to select the deterministic cohort and rebuilds the classifier with [pilot.py](databricks/pilot.py). The classifier pools observed automation rates from the training data and uses issue type and available ticket metadata. The [pipeline investigation](databricks/databricks_preprocessing_investigation.py) builds matched reference, incident, and restoration traces before calling the diagnostic engine.

The notebooks expect the project’s Unity Catalog volume, reviewed evaluation worksheets, and access to the source MLflow artifacts in the original workspace. The local test above is the standalone reproduction path. The run IDs below identify the saved evidence in that workspace.

| Experiment | MLflow run |
| --- | --- |
| Routing replay | `b14382fedac04314b4ebd60038860f5c` |
| Broken handoff | `c3eeb02a0aaf4655909f8ed62a39a7b3` |
| Competing changes | `59eb3b4f59434f0c953c6fb9fa8ed138` |
| Held-out preprocessing benchmark | `4f1a6ce7cb68476e8b8fa18d2917cdb8` |

The browser displays all eight verified comparisons and the six diagnostic validation cases from saved Databricks traces. The scenarios are controlled, the outcomes are synthetic, and the ticket-mix change is a reweighting experiment.

Source data comes from the [synthetic support-ticket dataset](https://huggingface.co/datasets/s2pidape/support-ticket-dataset), licensed under CC BY 4.0.
