from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.dont_write_bytecode = True
from tasks.entrypoints import render_entry

if __name__ == "__main__":
    raise SystemExit(render_entry("triple_franka_relay"))
