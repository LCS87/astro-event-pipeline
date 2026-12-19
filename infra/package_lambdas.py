"""Empacota as Lambdas em ``dist/<funcao>.zip`` prontas para deploy.

Layout do zip (o handler referencia o pacote):
    ingestion_lambda/handler.py
    notification_lambda/handler.py
    shared/... (config + db, importado como `from shared import ...`)
    <dependências pip> (psycopg2; boto3 vem do runtime)

Uso:  python infra/package_lambdas.py
"""

import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKERS = ROOT / "workers"
DIST = ROOT / "dist"

FUNCTIONS = {
    "astro-ingestion": "ingestion_lambda",
    "astro-notification": "notification_lambda",
}


def _stage(function: str, package_dir: str, staging: Path) -> None:
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)
    shutil.copytree(
        WORKERS / package_dir, staging / package_dir, ignore=shutil.ignore_patterns("__pycache__")
    )
    shutil.copytree(
        WORKERS / "shared", staging / "shared", ignore=shutil.ignore_patterns("__pycache__")
    )
    # A Lambda roda Linux (Amazon Linux): pedimos explicitamente a wheel
    # manylinux cp311, senão o pip baixa o pacote da plataforma do host
    # (ex.: .pyd do Windows) e o zip quebra em runtime.
    subprocess.run(
        [
            sys.executable,
            "-m",
            "pip",
            "install",
            "--quiet",
            "--only-binary=:all:",
            "--platform",
            "manylinux2014_x86_64",
            "--python-version",
            "3.11",
            "--implementation",
            "cp",
            "--abi",
            "cp311",
            "--target",
            str(staging),
            "-r",
            str(WORKERS / "requirements-lambda.txt"),
        ],
        check=True,
    )
    # pip e setuptools não são necessários em runtime e incham o zip.
    for junk in ("pip", "pip-*", "setuptools", "setuptools-*", "pkg_resources", "__pycache__"):
        for path in staging.rglob(junk):
            shutil.rmtree(path) if path.is_dir() else path.unlink()


def _zip_dir(function: str, staging: Path) -> Path:
    DIST.mkdir(exist_ok=True)
    target = DIST / f"{function}.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(staging.rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts:
                zf.write(path, path.relative_to(staging))
    return target


def main() -> None:
    staging_root = DIST / "_staging"
    for function, package_dir in FUNCTIONS.items():
        staging = staging_root / function
        _stage(function, package_dir, staging)
        target = _zip_dir(function, staging)
        print(f"{target.relative_to(ROOT)}  ({target.stat().st_size / 1e6:.1f} MB)")
    shutil.rmtree(staging_root, ignore_errors=True)
    print("OK. Pacotes prontos em dist/.")


if __name__ == "__main__":
    main()
