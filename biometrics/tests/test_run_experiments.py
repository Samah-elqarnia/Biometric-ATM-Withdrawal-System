"""Regression test for E1-6: run_experiments.py must not overwrite the committed metrics.json."""

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
COMMITTED = ROOT / "biometrics" / "evaluation" / "results"


def _load_script():
    pytest.importorskip("scipy")  # extras optionnels « evaluation »
    pytest.importorskip("matplotlib")
    spec = importlib.util.spec_from_file_location(
        "run_experiments_under_test", ROOT / "scripts" / "run_experiments.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_default_output_dir_is_not_the_committed_results_dir():
    module = _load_script()
    default = Path(module.DEFAULT_OUTPUT_DIR).resolve()
    assert default != COMMITTED.resolve()
    assert COMMITTED.resolve() not in default.parents


def test_parser_default_matches_constant_and_accepts_override(tmp_path):
    module = _load_script()
    parser = module.build_parser()
    assert Path(parser.parse_args([]).output_dir).resolve() != COMMITTED.resolve()
    assert Path(parser.parse_args(["--output-dir", str(tmp_path)]).output_dir) == tmp_path
