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

artifact = joblib.load(MODELS / "random_forest_v1.0.0.joblib")
X = np.load(CACHE / "training_X_v1.0.0.npy", mmap_mode="r")
y = np.load(CACHE / "training_y_v1.0.0.npy", mmap_mode="r")

test = metadata["split_ranges"]["test"]
start, end = test["start"], test["end_exclusive"]

names = artifact["feature_names"]
indices = [metadata["feature_names"].index(name) for name in names]

X_test = np.asarray(X[start:end, indices], dtype=np.float32)
y_test = np.asarray(y[start:end], dtype=np.uint8)

probabilities = artifact["model"].predict_proba(X_test)[:, 1]
threshold = float(artifact["threshold"])

false_negative_indices = np.flatnonzero(
    (y_test == 1) & (probabilities < threshold)
)

print("False negatives:", len(false_negative_indices))

for index in false_negative_indices:
    print("\n" + "=" * 55)
    print("Original array row:", int(start + index))
    print("Test-relative row:", int(index))
    print("Fraud probability:", float(probabilities[index]))

    for name, value in zip(names, X_test[index]):
        print(f"{name:40s} {float(value):.8f}")
