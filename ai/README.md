# AI: caries screening pipeline

This folder holds the Python package `dentalai`: data auditing, dataset preparation, training wrappers, threshold selection, the screening web app and the evaluation tools behind the kit's AI.

> The AI output is a screening aid, not a diagnosis. Every finding has to be confirmed by a dentist.

## What is in here

| Path | Content |
| --- | --- |
| `src/dentalai/audit/` | Dataset audit, duplicate search (perceptual hash), format converters, patient-level splits, YOLO preparation of the 6,313-image caries set |
| `src/dentalai/findings/` | Caries detector training and inference (Ultralytics YOLO11) |
| `src/dentalai/toothmap/` | Tooth segmentation with FDI classes: IOP-Compass preparation, inference, overlays |
| `src/dentalai/eval/` | Threshold selection on the validation set, tooth-map metrics, end-to-end evaluation with patient-level bootstrap, error analysis |
| `src/dentalai/fusion/` | Assigns each caries finding to a tooth and builds the dental chart |
| `src/dentalai/capture/` | Image quality gate (blur, exposure) and optional view classifier |
| `src/dentalai/report/` | Odontogram (PNG/SVG), overlays and an Arabic PDF report |
| `scripts/colab_chart_app.py` | **The screening app used in the project**: caries detection, three risk levels and a six-region dental chart (Gradio) |
| `scripts/app.py` | Five-view capture wizard for the full pipeline |
| `configs/` | Every path and threshold, one YAML file per stage |
| `tests/` | 43 unit tests (`pytest -q`) |

## Results

| Model | Data | Input | Validation mAP50 |
| --- | --- | --- | --- |
| YOLO11 detector (run `E2`) | 6,313 intraoral photographs, boxes around visible caries | 1024 px | about 0.87 |

The validation set was also used to choose the low / medium / high thresholds, so this number is somewhat optimistic. Test-set results are not published yet. The tooth segmentation model (FDI classes, trained on IOP-Compass) is still in training, so the chart currently works per region (sextant), not per tooth.

## Install

```bash
cd ai
pip install -e ".[dev]"          # core + tests
pip install -e ".[dev,train,app]" # + Ultralytics, MLflow, Gradio (GPU machine or Colab)
pytest -q
```

## Run the screening app

The app needs the trained weights, which are not stored in git. Point it to them with two environment variables (the defaults are the Colab paths used during the project):

```bash
export DENTAL_WEIGHTS=/path/to/caries_E2_1024.pt
export DENTAL_THRESHOLDS=/path/to/thresholds_E2.yaml
python scripts/colab_chart_app.py   # prints a public *.gradio.live link
```

Open the link in a browser, or paste it into the **AI** tab of the Android app. Upload up to five standard views (frontal, right buccal, left buccal, upper occlusal, lower occlusal) and press **Analyze**. Use the **Mirror** option for photographs taken with a dental mirror.

## Training workflow

### 1. Audit the data

```bash
python -m dentalai.audit.audit_dataset --dataset /path/to/6313 --output outputs/audit
python -m dentalai.audit.find_duplicates --dataset /path/to/6313 --output outputs/dups
```

The audit report answers the basic questions first: photographs or X-rays, boxes or polygons, and whether patient IDs can be recovered from the file names.

### 2. Prepare the caries set

```bash
python -m dentalai.audit.prepare_yolo --images /content/ds_yolo/images --labels /content/ds_yolo/labels \
    --config configs/prepare_6313.yaml
```

This drops images with broken labels, merges the `D` and `d` classes into one `caries` class, extracts the patient code from the file name and splits by patient. The split refuses to run if an image has no patient ID, and raises an error if one patient appears in two splits.

### 3. Train and pick thresholds

```bash
python -m dentalai.findings.train --override imgsz=1024 name=E2
python -m dentalai.findings.infer --list data/splits/val.txt --images-root data/processed/images --out preds/val
python -m dentalai.eval.choose_thresholds --pred-dir preds/val --list data/splits/val.txt \
    --images-root data/processed/images --labels-root data/processed/labels
```

`choose_thresholds` writes `configs/thresholds.yaml`. Both `findings.infer` and `choose_thresholds` refuse to run on a file called `test.txt`, so the test set cannot leak into tuning.

### 4. Tooth map (FDI) on IOP-Compass

```bash
python -m dentalai.toothmap.prepare_iop --zip IOP-Compass-v4.zip --out /content/iop_yolo --scan-only
python -m dentalai.toothmap.prepare_iop --zip IOP-Compass-v4.zip --out /content/iop_yolo
python -m dentalai.findings.train --config /content/iop_yolo/toothmap_train.yaml
```

The script streams the archive without extracting it, resizes to 1280 px, writes YOLO-seg labels with one class per FDI tooth, splits by patient and writes a ready `toothmap_train.yaml`. Horizontal flip is disabled (`fliplr=0`) because a flip swaps tooth 11 with tooth 21.

### 5. Full pipeline and evaluation

```bash
python -m dentalai.pipeline --session data/sessions/S0001
python -m dentalai.eval.eval_e2e --sessions data/test_sessions --gt data/test_gt.csv --out outputs/e2e
python -m dentalai.eval.error_analysis --teeth outputs/e2e/e2e_teeth.csv --sessions data/test_sessions --out outputs/errors
python scripts/export_and_bench.py --config configs/bench.yaml
```

`eval_e2e` logs every run in `TEST_RUNS.log` and warns when the test set is evaluated twice. Confidence intervals use a patient-level bootstrap.

## Offline demo (no data, no GPU)

```bash
python scripts/make_demo_session.py --out data/demo_sessions --n 5
python -m dentalai.pipeline --session data/demo_sessions/S0001 --toothmap-backend mock --findings-backend mock
```

The `mock` backends read the answer from files next to each image. They exist to test the wiring of the pipeline, so their numbers say nothing about model quality.

## Notes

- `fliplr=0.5` is safe for the caries model because caries has no left or right. Any tooth-numbering model must use `fliplr=0`; `mirror_fdi` in `common.py` handles manual flips.
- Findings below `t_low` never reach the chart. Findings that do not land on a tooth are logged as `unassigned` in `fusion_log.json`; a high count usually points to a tooth-map problem.
- Datasets and weights are not part of this repository. See the dataset links in the main README.
