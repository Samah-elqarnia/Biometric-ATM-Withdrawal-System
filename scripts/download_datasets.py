"""Download public, labelled biometric datasets from GitHub.

No credentials are required. The downloaded files stay in data/ and are ignored by Git.
"""

from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"

DATASETS = {
    "olivetti": "https://ndownloader.figshare.com/files/5976027",
    "socofing": "https://codeload.github.com/angeliquebouchard/SOCOfing/zip/refs/heads/main",
}


def download(name: str, url: str) -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    suffix = ".mat" if name == "olivetti" else ".zip"
    target = RAW / f"{name}{suffix}"
    minimum = 1_000_000 if name == "olivetti" else 10_000_000
    if target.exists() and target.stat().st_size > minimum:
        print(f"[skip] {target}")
        return
    print(f"[download] {url}")
    subprocess.run(
        ["curl", "-L", "--fail", "--retry", "3", "--max-time", "900", url, "-o", str(target)],
        check=True,
    )


def main() -> None:
    for name, url in DATASETS.items():
        download(name, url)


if __name__ == "__main__":
    main()
