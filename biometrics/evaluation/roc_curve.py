import json
from pathlib import Path

import matplotlib.pyplot as plt


def write_roc_curve(roc_rows: list[dict], output_path: str) -> None:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    tpr = [row["tpr"] for row in roc_rows]
    far = [row["far"] for row in roc_rows]
    fig, axis = plt.subplots(figsize=(6, 6))
    axis.plot(far, tpr, marker=".")
    axis.plot([0, 1], [0, 1], "--", label="Aléatoire")
    axis.set_xlabel("FAR")
    axis.set_ylabel("TPR")
    axis.set_title("Courbe ROC")
    axis.grid(True)
    axis.legend()
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def write_roc_json(roc_rows: list[dict], output_path: str) -> None:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(roc_rows, indent=2), encoding="utf-8")
