"""Usage: python run_cond.py <PoB checkout> <conditions-excerpt dir>. One engine process per batch (hit, then def)."""
import sys
from pob2mcp.engine import Pob2Engine
d = sys.argv[2].replace("\\", "/").rstrip("/") + "/"
for mode in ("hit", "def"):
    e = Pob2Engine(sys.argv[1])
    print(mode, e.eval_lua('SCEN_DIR="' + d + '" MODE="' + mode + '" return dofile("' + d + 'scripts/runner_cond.lua")'))
