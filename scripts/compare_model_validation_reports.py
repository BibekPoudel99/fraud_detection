import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "docs" / "results"

FILES = [
    "random_forest_v1.0.0.json",
    "random_forest_ablation_v1.0.0.json",
    "random_forest_stateful_ablation_v1.0.0.json",
]

for filename in FILES:
    path = RESULTS / filename

    print("\n" + "=" * 70)
    print(filename)
    print("=" * 70)

    if not path.exists():
        print("FILE NOT FOUND")
        continue

    result = json.loads(path.read_text(encoding="utf-8"))
    print(json.dumps(result, indent=2))
