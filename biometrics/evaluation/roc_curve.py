import json
from pathlib import Path

import matplotlib.pyplot as plt


def write_roc_curve(roc_rows: list[dict], output_path: str, title: str = "") -> None:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    tpr = [row["tpr"] for row in roc_rows]
    far = [row["far"] for row in roc_rows]
    fig, axis = plt.subplots(figsize=(6, 6))
    axis.plot(far, tpr, label=title or "ROC")
    axis.plot([0, 1], [0, 1], "--", label="Aléatoire")
    axis.set_xlabel("FAR")
    axis.set_ylabel("TPR")
    axis.set_title(f"Courbe ROC — {title}" if title else "Courbe ROC")
    axis.grid(True)
    axis.legend()
    fig.tight_layout()
    fig.savefig(path, metadata={"Date": None})
    plt.close(fig)
    # Matplotlib emits spaces before line breaks inside SVG path data.
    # XML still separates coordinates with newlines after trimming, while
    # the generated artifact stays clean under `git diff --check`.
    if path.suffix.lower() == ".svg":
        content = path.read_text(encoding="utf-8")
        path.write_text(
            "\n".join(line.rstrip() for line in content.splitlines()) + "\n",
            encoding="utf-8",
        )


def write_roc_json(roc_rows: list[dict], output_path: str) -> None:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(roc_rows, indent=2), encoding="utf-8")
