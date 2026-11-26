"""Run the full ETL. Step 1 needs network (set SKIP_FETCH=1 to reuse raw_cache/)."""
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
steps = ["fetch_sources.py", "build_feedstocks.py", "build_policy.py", "build_economics.py",
         "build_generators.py", "build_upgraders.py", "write_manifest.py", "validate_package.py"]
if os.environ.get("SKIP_FETCH"):
    steps = steps[1:]
for s in steps:
    print(f"\n=== {s} ===", flush=True)
    r = subprocess.run([sys.executable, str(HERE / s)], cwd=HERE)
    if r.returncode:
        sys.exit(r.returncode)
