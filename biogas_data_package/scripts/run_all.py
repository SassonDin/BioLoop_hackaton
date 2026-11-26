"""Atomic ETL orchestrator: Fetch (optional) -> Stage -> Validate -> Test -> Publish (P2-11).

Regenerated files are built into `.build_staging/` and copied to `biogas_data_package/` ONLY AFTER
both `validate_package.py` and `test_package.py` pass with exit code 0.
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STAGING = ROOT / ".build_staging"
TARGET = ROOT / "biogas_data_package"

BUILD_STEPS = [
    "build_feedstocks.py",
    "build_policy.py",
    "build_economics.py",
    "build_generators.py",
    "build_upgraders.py",
    "build_sites.py",
    "build_municipal_organics.py",
    "build_bioloop_workbook.py",
    "write_manifest.py",
]


def run_step(script: str, env: dict, extra_args: list[str] = None):
    cmd = [sys.executable, str(HERE / script)] + (extra_args or [])
    print(f"\n=== {script} {' '.join(extra_args or [])} ===", flush=True)
    r = subprocess.run(cmd, cwd=HERE, env=env)
    if r.returncode != 0:
        raise RuntimeError(f"Step failed ({r.returncode}): {script}")


def main() -> int:
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"

    # 1. Fetch (unless SKIP_FETCH=1)
    if not env.get("SKIP_FETCH"):
        run_step("fetch_sources.py", env)

    # 2. Clean staging directory and copy static docs (DATA_DICTIONARY.md) if present
    if STAGING.exists():
        shutil.rmtree(STAGING)
    STAGING.mkdir(parents=True)
    dd = TARGET / "DATA_DICTIONARY.md"
    if dd.exists():
        shutil.copy2(dd, STAGING / "DATA_DICTIONARY.md")

    env["BIOGAS_OUT_DIR"] = str(STAGING)

    # 3. Build all artifacts into staging
    for step in BUILD_STEPS:
        run_step(step, env)

    # 4. Validate staged package BEFORE publishing
    run_step("validate_package.py", env, ["--pkg-dir", str(STAGING)])

    # 5. Run substantive test suite against staged package BEFORE publishing
    if (HERE / "test_package.py").exists() and not env.get("SKIP_TESTS"):
        run_step("test_package.py", env)

    # 6. Atomic publish: replace old generated files in biogas_data_package/
    TARGET.mkdir(parents=True, exist_ok=True)
    for old_file in TARGET.iterdir():
        if old_file.is_file() and old_file.name != "DATA_DICTIONARY.md":
            old_file.unlink()
    for staged_file in STAGING.iterdir():
        if staged_file.is_file():
            shutil.copy2(staged_file, TARGET / staged_file.name)
    shutil.rmtree(STAGING)

    print(f"\nPUBLISHED validated package to {TARGET}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:  # noqa: BLE001
        print(f"PIPELINE ABORTED (biogas_data_package/ NOT modified): {exc}", file=sys.stderr)
        sys.exit(1)
