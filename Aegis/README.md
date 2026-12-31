# Aegis · Explainable predictive maintenance

Aegis uses industrial sensor readings to estimate machine failure risk. Pick a machine to inspect its history, compare SHAP and LIME explanations, or test changes to the readings. The dashboard runs locally with Flask, scikit-learn, SQLite and vanilla JavaScript.

[Quick start](#quick-start) · [Technical guide](docs/guide.md) · [Example analysis](docs/analysis.png) · [Verification](docs/verification.md)

![Aegis fleet overview for 24 simulated machines, with risk distributions, trust tiers and recent alerts](docs/overview.png)

## Quick start

Use **64-bit Python 3.13** with pip and venv. Extract the entire archive or clone the repository. Open the folder containing `app.py` in VS Code.

**Windows**

```powershell
py -3.13 .\start_aegis.py
```

**Linux or macOS**

```bash
python3.13 start_aegis.py
```

You can also select the Python 3.13 interpreter in VS Code and run **start_aegis.py** with **Run Python File in Terminal**. The included **Start Aegis** configuration works with the Python debugger.

The first launch creates `.venv`, downloads Python dependencies and loads the bundled model. Allow several minutes with an internet connection. Later launches reuse the environment. The launcher opens your browser and prints the local address, usually `http://127.0.0.1:5000/`. Keep the terminal open and press **Ctrl+C** to stop. No API keys, Node installation or training step are required.

## Try it

1. **Overview** opens with 24 simulated machines and 48 readings per machine. Select a machine to inspect the latest reading.
2. In **Analyze**, choose **High risk**. The bundled model shows **97.73%** failure probability for this example. Compare the explanations and move a slider to see how the prediction changes.
3. In **Import data**, choose [maintenance_data.csv](data/maintenance_data.csv) and click **Score readings**. The bundled model scores all 24,000 rows and flags 3,298 at or above the 50% threshold. Trust and top drivers load for visible rows first. Select **Calculate all details** before exporting if you need every row explained.
4. In **Live monitor**, start a simulated stream or select a saved machine. **Connect & API** contains request examples and the accepted fields and units.

## Model and scope

Gradient boosting and random forest predictions feed a logistic model. Isotonic calibration produces a failure probability. A separate trust score combines prediction confidence, explanation stability and class reliability. The counterfactual view looks for changes that would reduce the model's predicted risk.

| Bundled model | Result |
| --- | ---: |
| Held-out synthetic readings | 4,800 |
| Accuracy | 94.15% |
| F1 score | 0.7980 |
| ROC AUC | 0.9761 |

These results come from [the bundled evaluation](models/evaluation.json). **Conference results** shows a separate study for reference. Aegis uses synthetic data for research and demonstration. It has no field validation, equipment control or work-order integration.

## Repository layout

| Path | Contents |
| --- | --- |
| [app.py](app.py) | Flask application, local API, model registry and retraining |
| [start_aegis.py](start_aegis.py) | Environment setup and browser launcher |
| [ml/](ml/) | Input validation, batch scoring, explanations, trust, training and SQLite storage |
| [models/](models/) | Trained ensemble, evaluation, version metadata and demo cache |
| [data/](data/) | Synthetic training corpus, demo history and conference reference values |
| [static/](static/) and [templates/](templates/) | Dashboard, charts, CSV worker, fonts and HTML |
| [scripts/](scripts/) | Data generation, model training, demo cache and optional paper extraction |
| [tests/](tests/) | Model, API, CSV and browser tests |
| [docs/](docs/) | Screenshots, methodology, API examples and verification |

## Development

After the first launch, stop the server and activate the environment to use the commands below.

| Shell | Activation |
| --- | --- |
| Windows PowerShell | `.\.venv\Scripts\Activate.ps1` |
| Windows Command Prompt | `.venv\Scripts\activate.bat` |
| Linux or macOS | `source .venv/bin/activate` |

If PowerShell blocks activation, substitute `.\.venv\Scripts\python.exe` for `python` below. Run `python app.py` to serve the dashboard without auto-opening a browser. To install manually in an existing clean Python 3.13 environment, run `python -m pip install -r requirements.txt`.

## Tests

From the project root, with the environment active, run the model, API and CSV tests.

```bash
python -m unittest discover -v
```

The [GitHub Actions workflow](.github/workflows/tests.yml) runs the same suite on Windows and Linux. The optional browser tests require Playwright and Chromium.

```bash
python -m pip install playwright
python -m playwright install chromium
python tests/browser_check.py
python tests/import_benchmark.py
```

## Local data and Git

The application binds to the loopback interface. Keep it local. The database in `data/aegis.db`, virtual environment, logs, backups and test captures stay outside Git. Keep the bundled CSV files and model artifacts in the repository so a fresh clone starts with working predictions.

Retraining replaces tracked files inside `models/`. Use a separate working copy for private datasets and review staged changes before pushing. Only open trusted joblib models. The Inter font license is included in [static/fonts/OFL.txt](static/fonts/OFL.txt).

See the [technical guide](docs/guide.md) for the API, model assumptions, experiment results, training instructions and troubleshooting.
