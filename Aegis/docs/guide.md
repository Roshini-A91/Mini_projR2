# Aegis technical guide

[Quick start](../README.md#quick-start) · [Dashboard](overview.png) · [Example analysis](analysis.png)

## Dashboard walkthrough

1. Open **Conference results**. The reported study values come from the two Word files. The included extraction script compared the configuration, calibration, explanation and trust results and saved matching values to `data/paper.json`. This file is used only by the reference view. The app reads the saved JSON directly. The two Word documents are only needed if you want to repeat the extraction.
2. Open **Overview** to see the latest reading per machine. The initial fleet has 24 machines and 1152 time points in total. The cache is keyed to the trained model timestamp and CSV content. The first start creates `data/aegis.db` in a background task. Reloading the demo replaces only demo rows.
3. In **Analyze**, select each example to run all three explainers. Use the sliders to test hypothetical changes. The original reading stays unchanged. A checked save box applies to a manual Run analysis. Selecting an example clears it. Use Print report to save as PDF in the browser.
4. In **Import data**, choose a UTF-8 CSV, paste readings or load the sample. Check the column mapping and units, then click **Score readings**. Aegis calculates failure risk for every valid row in batches of up to 24,000. It flags errors by row and calculates trust scores and top drivers for the 12 visible rows first. For a complete export, click **Calculate all details** and stay on this page until it finishes. This step runs repeated TreeSHAP calculations and can take much longer. Export uses the current filter and leaves pending details blank. The `details_status` column shows which are ready. If you save to the fleet, the same readings receive the additional details as they finish.
5. In **Live monitor**, select Failing and press Start. Pause and choose any saved ID to follow its history. Simulations generate and store readings separately. **Connect & API** supplies snippets and a route reference.
6. **Model & evaluation** shows measured results, including calibration changes, failure-detection curves and trust ablations. The retraining panel accepts a labelled CSV and preserves the previous model.

## Interpreting the two experiments

The manuscripts used 60 simulated time-series assets, engineered windows and an asset-level split. The paper reports 97.2% accuracy across all test windows. Its separate trust sample had 5 errors among 120 decisions. These figures were extracted from the text. The original generator, training run, split IDs, raw telemetry and fitted weights were unavailable. Matching the original experiment requires those artifacts.

The bundled predictor instead follows the supplied application specification. Each row represents a distinct machine snapshot. The response is the estimated probability of a synthetic binary outcome. It has no validated cycle or calendar forecast horizon. A risk probability for one reading is different from aggregate accuracy. The app does not infer true remaining life or reproduce the paper’s raw waveform features.

## Bundled model measurements

Read directly from `models/evaluation.json` for the model trained at 2026-12-20T07:46:24.857038+00:00. That file contains full-precision metrics, per-class results, histograms, curve coordinates and bootstrap intervals. Subsequent training can change the measurements, and the website reads the matching file at runtime.

The generated corpus contains 24,000 machines with 3,607 positive labels (15.029%). The stratified fitting, calibration and test splits contain 14,400, 4,800 and 4,800 rows respectively.

| Test metric | Before isotonic | After isotonic |
|---|---:|---:|
| accuracy | 0.941458 | 0.941458 |
| precision | 0.829596 | 0.829596 |
| recall | 0.768698 | 0.768698 |
| f1 | 0.797987 | 0.797987 |
| roc_auc | 0.976314 | 0.976059 |
| pr_auc | 0.895984 | 0.896147 |
| brier | 0.041629 | 0.042203 |
| log_loss | 0.137173 | 0.136800 |
| ece | 0.012575 | 0.013042 |

Log-loss fell slightly. Brier score and ECE rose slightly. The results do not establish an across-the-board improvement from calibration. PR AUC uses trapezoidal area under the precision-recall curve. ECE uses 15 equal-width probability bins.

### Explanation benchmark

The balanced sample has 100 held-out machines and 8 classification errors. The maximum absolute SHAP residual was 4.725e-08. Counterfactual search succeeded on 42 of 44 predicted failures. Sizes are reported for valid edits. Timings depend on hardware and concurrent work.

| Method | Deletion | Stability | Size | Validity | Median ms | p95 ms |
|---|---:|---:|---:|---:|---:|---:|
| TreeSHAP | 0.1074 | 0.9764 | 5.0000 | — | 23.8234 | 31.8428 |
| LIME | 0.1020 | 0.9382 | 8.0000 | — | 36.8538 | 45.8753 |
| Counterfactual | — | 0.8362 | 1.2857 | 0.9545 | 28.9518 | 59.9240 |

### Reliability of the decisions

| Variant | C, S, R weights | Correctness AUROC | AURC |
|---|---|---:|---:|
| C only | [1.0, 0.0, 0.0] | 0.739130 | 0.027803 |
| C+S | [0.7, 0.3, 0.0] | 0.734375 | 0.028293 |
| C+R | [0.6, 0.0, 0.4] | 0.739130 | 0.027715 |
| C+S+R free | [0.7, 0.2, 0.1] | 0.735734 | 0.028093 |
| Deployed | [0.7, 0.2, 0.1] | 0.735734 | 0.028093 |

The combined score did not improve correctness AUROC over confidence alone. The balanced sample contains few errors, and the intervals overlap. The area under the risk–coverage curve (AURC) uses expected ranks within ties. Lower is better.

| Tier | Machines | Share | Accuracy |
|---|---:|---:|---:|
| High | 82 | 82.00% | 92.68% |
| Medium | 5 | 5.00% | 100.00% |
| Low | 13 | 13.00% | 84.62% |

The calibration error target applies to high-tier selection on the calibration sample only. The balanced test sample has a different class mix. Its high-tier error exceeds the calibration target. Treat every action as a recommendation for human confirmation.

### Sample inference on the verification machine

| Calibration example | Failure probability | Trust | Tier | Elapsed ms |
|---|---:|---:|---|---:|
| healthy | 3.77% | 93.39% | High | 204.0 |
| borderline | 50.00% | 28.32% | Low | 250.9 |
| high | 97.73% | 95.02% | High | 418.8 |

The example buttons select observed calibration readings close to the desired risk levels. Each request runs the actual model. The time includes trust and all requested explanations. No individual score guarantees a correct decision.

## How it works

- The synthetic stress model standardizes tool wear, vibration, torque, thermal gap and operating hours. Coefficients, distributions and seed are implementation choices documented in `scripts/generate_dataset.py`. The training labels are generated independently of the manuscripts.
- Five stratified out-of-fold fits supply gradient-boosting margins and random forest probabilities to a logistic meta-model. Both base learners are then refitted on the entire fitting set. Isotonic regression uses an independent calibration split. The decision threshold is 0.5.
- TreeSHAP combines the two interventional attributions on the logistic score before calibration, with 30 training rows as background. LIME fits a local surrogate on calibrated probability using 1,500 samples and all eight features. Its slopes have different units from SHAP. Agreement is top-five Jaccard overlap.
- Counterfactuals greedily move actionable values toward healthy training means at fractions or multiples of median absolute deviation. Search stops on no improvement or after 50 iterations, then removes unnecessary changes. Class, air temperature and operating hours stay fixed. A successful edit reaches at most 0.45 predicted risk. A failed search does not prove no solution exists.
- Confidence is the absolute distance from 0.5 multiplied by two. Stability averages pairwise Jaccard overlap from ten perturbations to the lower half of features by global SHAP importance. Machine type stays categorical. Class reliability uses Beta-smoothed calibration precision.
- Trust weights maximize correctness AUROC on a calibration subsample. All deployed weights are at least 0.1. The unrestricted optimum is also stored. The high cutoff is the smallest observed trust value meeting the 2% calibration error target. If none qualifies, high routing is disabled. The low cutoff is the tenth percentile capped at the high cutoff. Estimated correctness is a separate isotonic fit on calibration observations.
- Deletion compares the change from masking the five leading features at training medians against 20 random masks. LIME stability uses five seeds. Counterfactual stability uses successful perturbed searches with at least two valid edit sets. The benchmark uses 1,000 bootstrap resamples of independent machine rows, with method-specific eligibility. One row per asset allows resampling at the machine level. These intervals do not measure variation across retraining runs.
- Risk levels use thresholds at 25%, 50% and 80%. Trust and risk are independent concepts. A high-risk reading can have high trust.

## API examples

PowerShell can load an example directly, then send a prediction and persist the same reading.

~~~powershell
$base = 'http://127.0.0.1:5000/api'
$reading = (Invoke-RestMethod "$base/model-info").samples.high
$reading | Add-Member -NotePropertyName machine_id -NotePropertyValue 'PRESS-01'
$body = $reading | ConvertTo-Json
Invoke-RestMethod "$base/predict" -Method Post -ContentType 'application/json' -Body $body
Invoke-RestMethod "$base/ingest" -Method Post -ContentType 'application/json' -Body $body
Invoke-RestMethod "$base/machines/PRESS-01/history"
~~~

Example JSON for POST /api/predict

~~~json
{
  "machine_id": "PRESS-01",
  "machine_type": "M",
  "air_temperature": 298.21344,
  "process_temperature": 309.67598,
  "rotational_speed": 1465.37053,
  "torque": 53.49634,
  "tool_wear": 257.12658,
  "vibration": 3.82981,
  "operating_hours": 15088.15942
}
~~~

Use numeric JSON values. Only machine type accepts a class string. Optional vibration and operating hours use fitting medians and trigger a warning. A channel entirely absent from uploaded training data becomes an uninformative constant at its schema midpoint, flagged in predictions. Ingest requires machine_id and accepts an optional ISO timestamp. Saved records include the model timestamp. Reload or rescore records after a model change. Only load model files you trust.

## Rebuilding the model

The dashboard already includes trained weights. To run a new experiment, work in a separate copy and activate the environment as described in the [README](../README.md#development). These commands overwrite the example CSVs, model, metrics and demo cache. Training and repeated explanations can take several minutes.

~~~powershell
python scripts/generate_dataset.py
python scripts/train_model.py
python -m unittest discover -v
python app.py
~~~

For a smaller rebuild use `python scripts/train_model.py --compact`. The bundled versions are recorded in `models/versions.json` and inside the model. An incompatible scikit-learn version triggers a compact rebuild from the bundled data on startup. The previous files are copied to `models/incompatible`. Evaluation results from a different training timestamp are never displayed. The startup fallback can change measured results. A fresh demo cache can be built with `python scripts/cache_demo.py` while the server is stopped.

For retraining in the UI, provide UTF-8 CSV with the required fields and a failure column containing 0 or 1. Include at least 300 independent readings and at least 20 per outcome. When IDs are supplied they must be unique to avoid leakage. Raw time series need a separate grouped training workflow. The server keeps one backup in `models/backup`. Restoring a model does not rewrite historical predictions. Training uses a background thread. Keep the process running until it finishes.

## Verification

See the [test instructions](../README.md#tests) for the automated suite and [verification notes](verification.md) for the scope of the checks. The browser tests use a temporary database, capture each view in both themes and exercise the mobile layout. The import benchmark measures the interval from choosing a file to the first visible risk results, including an automated click on **Score readings**. Full trust calculations run separately.

To repeat the optional manuscript comparison, supply both source Word files locally and run the command below. It regenerates `data/paper.json`. It does not change model weights.

~~~powershell
python scripts/extract_paper.py "path-to-original.docx" "path-to-shortened.docx"
~~~

## Troubleshooting

- Open the folder that contains both `app.py` and `requirements.txt`. Keep all subfolders together.
- If a download fails, reconnect and rerun `start_aegis.py`. The launcher records package installation messages in `startup.log`.
- If the virtual environment was moved from another computer, rename the local `.venv` directory and launch again. Python recreates the environment. Your readings stay in `data/aegis.db`.
- If port 5000 is busy, use the URL printed by the launcher. To choose a specific port in PowerShell, set `$env:PORT = '5050'` before launching.
- If no demo machines appear, check the message on **Overview** and select **Reload**. After retraining, rescoring the entire demo can take several minutes.
- After a model change, keep the weights, versions, evaluation and demo cache together. Restore from the original archive if you need to reproduce the bundled results.
