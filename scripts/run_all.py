import subprocess
import sys

COMMANDS = [
    ["python", "scripts/01_extract_schema.py", "--config", "config/settings.yaml"],
    ["python", "scripts/02_profile_tables.py", "--config", "config/settings.yaml"],
    ["python", "scripts/03_parse_workload.py", "--config", "config/settings.yaml"],
    ["python", "scripts/04_generate_candidates.py", "--config", "config/settings.yaml"],
    ["python", "scripts/05_build_benchmark.py", "--config", "config/settings.yaml"],
    ["python", "scripts/06_evaluate_methods.py", "--config", "config/settings.yaml"],
    ["python", "scripts/07_render_contract.py", "--config", "config/settings.yaml", "--method", "M6"],
]

for cmd in COMMANDS:
    print("\n$ " + " ".join(cmd))
    subprocess.run(cmd, check=True)

print("\nDone. Check artifacts/ for outputs.")
