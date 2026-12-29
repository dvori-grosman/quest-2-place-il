"""Run the three specialist tests, the team on s1-s4, and the official checker."""
import subprocess
import sys

from llm import load_env, used_models
from run_specialist import run_specialist
from team import SPECIALISTS, run, save
from world_tools import DATA, ROOT, SOLUTION, load

load_env(ROOT / ".env")
status = {}
jobs = [(s, run) for s in ("s2", "s4", "s3", "s1")] + [(role, run_specialist) for role in SPECIALISTS]
wanted = sys.argv[1:]
for name, job in jobs:
    if wanted and name not in wanted:
        continue
    print(f"\n=== {name} ===")
    used_models.clear()
    try:
        good = job(name) is not False
    except Exception as error:  # one failed job must not stop the others
        print("  failed:", error)
        good = False
    status[name] = {"ok": good, "models": sorted(set(used_models))}
record = SOLUTION / "yourProjectCode" / "last_run.json"
save(record, {**(load(record) if record.exists() else {}), **status})
print("\n=== Summary ===")
for name, result in status.items():
    print(f"  {name}: {'OK' if result['ok'] else 'FAILED'} {', '.join(result['models'])}")
subprocess.run([sys.executable, str(DATA / "selfValidationTool" / "validate.py"), str(SOLUTION / "outputs")])
