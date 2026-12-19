"""Usage: python run_lex.py <PoB checkout> <lexicon-excerpt dir>. One engine process per batch."""
import sys
from pob2mcp.engine import Pob2Engine
d = sys.argv[2].replace("\\", "/").rstrip("/") + "/"
S = d + "scripts/"
for runner in ("runner_lex.lua", "runner_lex_def.lua"):
    e = Pob2Engine(sys.argv[1])
    print(runner, e.eval_lua('SCEN_DIR="' + d + '" return dofile("' + S + runner + '")'))
