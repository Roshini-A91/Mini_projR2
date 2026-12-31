# Verification

[Quick start](../README.md#quick-start) · [Technical guide](guide.md)

## Reference build

The reference is the project embedded in the December 23 single-file distribution of Aegis. Its internal ZIP matched the launcher's SHA-256 value `1604197d8e0c5351efd28aecd7c8ab615255ab1fc92cb1804520df2666bff60a`. That value identifies the original embedded payload only.

The Flask app, machine learning modules, trained weights, demo cache, example datasets, scripts, tests, templates and static files are byte-identical to that payload. The repository changes cover setup instructions and diagnostics, dependency pins, Git settings, documentation and continuous integration. The launcher creates its own local environment. It skips the self-extraction step.

## Check the bundled model

Start the app before retraining. Check that **Overview** shows 24 machines, with 7 at risk and 6 critical. Choose each example in **Analyze**.

| Example | Failure probability | Trust score | Tier |
| --- | ---: | ---: | --- |
| Healthy | 3.77% | 93.39% | High |
| Borderline | 50.00% | 28.32% | Low |
| High risk | 97.73% | 95.02% | High |

The three reference responses include SHAP, LIME, counterfactual results and trust components. Timestamps and request durations vary between runs. For the complete synthetic CSV, check for 24,000 valid readings, zero invalid rows and 3,298 readings at or above 50% risk. This is a consistency check on the full corpus. The evaluation metrics in the [guide](guide.md) use the held-out split only.

## Automated checks

The [test commands](../README.md#tests) run from the repository root. Use the included model and datasets.

| Check | Coverage |
| --- | --- |
| [Model tests](../tests/test_ml.py) | Probability thresholds, SHAP residuals, deterministic LIME results, counterfactual validity, trust weights and metrics |
| [API tests](../tests/test_api.py) | Validation, batch scoring, simulated fleet, ingestion, history, retraining and restore |
| [Import tests](../tests/test_csv_fast.py) | All 24,000 probabilities against the calibrated ensemble within an absolute tolerance of 1e-12, missing fields, quoted rows and saved details |
| [Browser tests](../tests/browser_check.py) | Seven views, both themes, mobile layout, explanations, CSV export, live simulation, API and retraining |
| [Import benchmark](../tests/import_benchmark.py) | Selection through visible risk results, optional database save, row filters, navigation, validation and export |

## Import timing

One local run used Linux, 64-bit CPython 3.13.5, Playwright and headless Chromium 158. The benchmark selected each file and automatically clicked **Score readings**. It stopped after rendering the results table.

| Input | Save to fleet | Time to visible risk results |
| --- | --- | ---: |
| 1,152 demo readings | No | 0.29 s |
| 24,000 readings | No | 2.02 s |
| 24,000 readings | Yes | 2.47 s |

These timings depend on hardware and system load. They exclude the initial dependency installation, server startup and optional calculation of trust and SHAP details for every row. When using a locally installed Chromium executable, set `AEGIS_CHROMIUM` to its path before running the browser scripts.
