# AEGIS | Explainable predictive maintenance for Industrial IoT

AEGIS estimates equipment failure risk from eight sensor and machine inputs. Its local dashboard lets you inspect a fleet, compare TreeSHAP and LIME explanations, and test how changing a reading affects the prediction.

**94.15% accuracy · 76.87% recall · 0.9761 ROC-AUC** on 4,800 held-out synthetic records.

[Watch the demo](docs/output/AEGIS-Browser-Demo.mp4) · [Try the sample CSV](docs/output/Aegis-Demo-Inputs.csv) · [Inspect the predictions](docs/output/predictions.json) · [Technical guide](docs/guide.md)

![AEGIS fleet dashboard showing 24 simulated machines, risk levels and recent alerts](docs/output/AEGIS-Dashboard.png)

## Quick start

Use **64-bit Python 3.13** with pip and venv. Extract the ZIP or clone the repository. Open the folder containing `start_aegis.py`, `app.py` and `requirements.txt` in VS Code.

**Windows PowerShell**

```powershell
# If you are in the extracted ZIP's outer folder, enter the project first.
if (Test-Path .\Aegis\start_aegis.py) { Set-Location .\Aegis }
py -3.13 .\start_aegis.py
```

If the Windows Python launcher is unavailable, use `python .\start_aegis.py` with Python 3.13.

**Linux or macOS**

```bash
python3.13 start_aegis.py
```

The first launch downloads dependencies into `.venv` and loads the bundled model. Later launches reuse that environment. Open the address printed in the terminal, usually [http://127.0.0.1:5000](http://127.0.0.1:5000). Keep the terminal open and press **Ctrl+C** to stop the server.

## Reproduce a prediction

1. Open **Import data** and select [Aegis-Demo-Inputs.csv](docs/output/Aegis-Demo-Inputs.csv).
2. Click **Score readings**. Select **TRN-21779** to inspect its risk, trust score and explanation tabs.
3. Compare the original with **TRN-21779-CF**. Only the machine identifier and tool wear value differ.

| Output | Original reading | Simulated reading |
|---|---:|---:|
| Tool wear | 233.73 min | 140.06 min |
| Failure probability | 97.73% | 39.42% |
| Risk level | Critical | Moderate |
| Prediction at the 50% threshold | Failure | No failure |
| Trust score | 95.02% | 43.01% |
| Leading feature by absolute TreeSHAP contribution | Tool wear | Operating hours |

The predicted risk falls by **58.30 percentage points** using unrounded probabilities. The trust score also falls, so the model gives less support to the second classification. The [JSON output](docs/output/predictions.json) includes the input values, predictions, trust components and explanations for both rows.

![Prediction panel for TRN-21779 with critical risk and high trust](docs/output/AEGIS-Prediction.png)

## Why did AEGIS flag this machine?

Both methods rank tool wear and vibration first and second. TreeSHAP places operating hours third, while LIME places torque third. Compare the rankings because the two methods explain different quantities.

| TreeSHAP | LIME |
|---|---|
| Contributions to the ensemble log-odds before calibration | Local approximation of calibrated probability using 1,500 samples |
| ![TreeSHAP feature contributions](docs/output/AEGIS-TreeSHAP.png) | ![LIME local weights](docs/output/AEGIS-LIME.png) |

<details>
<summary>Compare the feature rankings</summary>

![Four of the top five features overlap, giving 66.7% Jaccard agreement](docs/output/AEGIS-Compare.png)

</details>

### Counterfactual scenario

For a failure probability of at least 50%, AEGIS searches for changes to permitted inputs that bring predicted risk to 45% or lower. The tool wear example shows how the **model** responds to a hypothetical reading. It does not establish that a maintenance action will produce that outcome.

![Counterfactual reducing simulated tool wear from 233.73 to 140.06 minutes](docs/output/AEGIS-Counterfactual.png)

## Model and data

The [synthetic dataset](data/maintenance_data.csv) contains 24,000 records. A stratified split with seed 1729 allocates 14,400 to training, 4,800 to calibration and 4,800 to testing. The 24-machine fleet on the dashboard is a separate demonstration.

- **Inputs** include machine type (L, M or H), air and process temperatures (K), rotational speed (rpm), torque (N·m), tool wear (min), vibration (mm/s) and operating hours (h). Missing vibration or operating hours use training medians.
- **Prediction** combines gradient boosting (260 trees, depth 3) and random forest (150 trees, maximum depth 10). Logistic regression learns from five-fold out-of-fold predictions. Isotonic regression calibrates the resulting probability.
- **Trust** combines confidence, stability of the top SHAP features under small perturbations and historical precision for the machine type. The weighted score determines a low, medium or high trust tier. A trust score is distinct from failure probability and from the estimated probability of a correct classification.

## Evaluation

The [saved evaluation](models/evaluation.json) covers the bundled full model. The dashboard's **Conference results** tab describes a separate study.

| Metric | Before calibration | After calibration |
|---|---:|---:|
| Accuracy | 94.15% | 94.15% |
| Precision | 82.96% | 82.96% |
| Recall | 76.87% | 76.87% |
| F1 score | 0.7980 | 0.7980 |
| ROC-AUC | 0.97631 | 0.97606 |
| PR-AUC | 0.89598 | 0.89615 |
| Brier score | 0.04163 | 0.04220 |
| Log loss | 0.13717 | 0.13680 |
| Expected calibration error | 0.01257 | 0.01304 |

| ROC curve | Probability calibration |
|---|---|
| ![ROC curve before and after calibration](docs/output/roc.png) | ![Predicted and observed failure rates](docs/output/calibration.png) |

Calibration slightly reduced log loss but increased the Brier score and expected calibration error. Classification metrics were unchanged at the 50% threshold.

### Confusion matrix

| Actual class | Predicted healthy | Predicted failure |
|---|---:|---:|
| Healthy | 3,964 | 114 |
| Failure | 167 | 555 |

AEGIS detected 555 of 722 failures and missed 167. It raised 114 false alarms. [View the confusion matrix and score distribution](docs/output/confusion.png).

## Development

The app uses Flask, SQLite, HTML, CSS and JavaScript. The ML pipeline uses scikit-learn, NumPy, pandas, SciPy, SHAP, LIME and Joblib. Exact versions are in [requirements.txt](requirements.txt).

| Location | Purpose |
|---|---|
| [app.py](app.py) | Flask routes, prediction API and model registry |
| [ml/](ml/) | Validation, stacking, calibration, explanations, trust and storage |
| [data/](data/) and [models/](models/) | Synthetic inputs, trained model and evaluation results |
| [templates/](templates/) and [static/](static/) | Dashboard layout, styles and interactive charts |
| [scripts/](scripts/) and [tests/](tests/) | Training, data generation and automated checks |
| [docs/output/](docs/output/) | Screenshots, demo video, input CSV and sample predictions |

After first launch, stop the server and run the tests from the project root.

```powershell
# Windows PowerShell
.\.venv\Scripts\python.exe -m unittest discover -v
```

```bash
# Linux or macOS
.venv/bin/python -m unittest discover -v
```

For optional retraining, run `python scripts/train_model.py` with the virtual environment activated. This replaces files in `models/`. Use a separate working copy to preserve the bundled evaluation. See the [verification notes](docs/verification.md) for additional checks.

## Scope

AEGIS is a local research prototype evaluated on synthetic data. It has no industrial field validation or equipment control. Review predictions with a qualified engineer before considering maintenance decisions. Keep the server local, load only trusted model files and keep private CSVs, the local database and virtual environment out of Git.
