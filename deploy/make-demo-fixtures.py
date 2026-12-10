#!/usr/bin/env python3
"""Ecrit des captures SYNTHETIQUES (PNG 128x128, textures) pour la demonstration docs/demo.md.

    PYTHONDONTWRITEBYTECODE=1 .venv/bin/python deploy/make-demo-fixtures.py [dossier]

Par defaut le dossier est <repertoire temporaire du systeme>/atm-demo-fixtures. Les fichiers
sont reproductibles (graines fixes) et ne representent aucune personne : ce ne sont ni de vrais
visages ni de vraies empreintes. Le script reutilise biometrics.evaluation.experiments.generate_capture
sans le modifier. Il n'ecrit que dans le dossier indique (cree si besoin) et ne touche pas au depot.
"""
from __future__ import annotations

import sys
import warnings
from pathlib import Path
from tempfile import gettempdir

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
warnings.filterwarnings("ignore", category=UserWarning)

from biometrics.evaluation.experiments import generate_capture  # noqa: E402

MODALITIES = (("visage", "face"), ("empreinte", "fingerprint"))

# (prefixe de fichier, graine d'identite, graine de capture, description)
SETS = (
    ("clientA_enrolement", 101, 1000, "client A : captures d'enrolement"),
    ("clientA_retrait", 101, 1001, "client A : nouvelles captures du MEME client (a accepter)"),
    ("clientB_enrolement", 102, 1000, "client B : captures d'enrolement"),
    ("clientB_retrait", 102, 1001, "client B : nouvelles captures du MEME client (a accepter)"),
    ("inconnu", 155, 1, "autre identite synthetique (a refuser)"),
)


def main() -> int:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(gettempdir()) / "atm-demo-fixtures"
    out.mkdir(parents=True, exist_ok=True)
    for prefix, identity, capture_no, description in SETS:
        for french, modality in MODALITIES:
            path = out / f"{prefix}_{french}.png"
            path.write_bytes(generate_capture(identity, capture_no, modality))
        print(f"{prefix}_visage.png, {prefix}_empreinte.png : {description}")
    print(f"{len(SETS) * 2} fichiers ecrits dans {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
