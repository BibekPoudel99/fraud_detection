import json
from pathlib import Path

import joblib
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "data" / "cache"
MODELS = ROOT / "models"

metadata = json.loads(
    (CACHE / "training_arrays_v1.0.0.json").read_text(encoding="utf-8")
)

artifact = joblib.load(
    MODELS / "random_forest_ablation_v1.0.0.joblib"
)

result = json.loads(
    (ROOT / "docs" / "results" / "random_forest_ablation_v1.0.0.json")
    .read_text(encoding="utf-8")
)

X = np.load(CACHE / "training_X_v1.0.0.npy", mmap_mode="r")
y = np.load(CACHE / "training_y_v1.0.0.npy", mmap_mode="r")

test = metadata["split_ranges"]["test"]
start, end = test["start"], test["end_exclusive"]

names = artifact["feature_names"]
indices = [
    metadata["feature_names"].index(name)
    for name in names
]

X_test = np.asarray(X[start:end, indices], dtype=np.float32)
y_test = np.asarray(y[start:end], dtype=np.uint8)

probabilities = artifact["model"].predict_proba(X_test)[:, 1]
threshold = float(result["threshold"])

false_negatives = np.flatnonzero(
    (y_test == 1) & (probabilities < threshold)
)

print("Features used:", names)
print("Threshold:", threshold)
print("Remaining false negatives:", len(false_negatives))

for index in false_negatives:
    print("\n" + "=" * 60)
    print("Training-array position:", int(start + index))
    print("Probability:", float(probabilities[index]))

    for name, value in zip(names, X_test[index]):
        print(f"{name:40s} {float(value):.8f}")
