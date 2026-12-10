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

# Regle de choix des graines (independante des resultats) : on reprend EXACTEMENT les essais
# de l'evaluation (biometrics.evaluation.experiments.build_dataset) : l'identite d'indice i a la
# graine 100 + i, sa capture c la graine de capture 1000 + 10 * i + c. Client A = indice 20,
# client B = indice 21 (les deux premieres identites de la partie TEST), enrolement = capture 0,
# retrait = capture 1 (paire authentique de l'evaluation) ; « inconnu » = indice 39 (derniere
# identite de test), capture 1 (essai imposteur de l'evaluation). Les anciennes graines
# (101/102, captures 1000/1001, 155) n'etaient pas celles de l'evaluation : la paire du client A
# y tombait dans la queue de la distribution (empreinte 0.8803 < Te).
def _seeds(index: int, capture: int) -> tuple[int, int]:
    return 100 + index, 1000 + 10 * index + capture


# (prefixe de fichier, graine d'identite, graine de capture, description)
SETS = (
    ("clientA_enrolement", *_seeds(20, 0), "client A : captures d'enrolement"),
    ("clientA_retrait", *_seeds(20, 1), "client A : nouvelles captures du MEME client (a accepter)"),
    ("clientB_enrolement", *_seeds(21, 0), "client B : captures d'enrolement"),
    ("clientB_retrait", *_seeds(21, 1), "client B : nouvelles captures du MEME client (a accepter)"),
    ("inconnu", *_seeds(39, 1), "autre identite synthetique (a refuser)"),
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
