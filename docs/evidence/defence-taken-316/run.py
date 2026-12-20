"""Run custom_taken.lua in PoB at 2e216b1. Usage: python run.py <PoB checkout> <this directory>"""
import sys
from pob2mcp.engine import Pob2Engine
e = Pob2Engine(sys.argv[1])
d = sys.argv[2].replace("\\", "/").rstrip("/") + "/"
print(e.eval_lua('SCEN_DIR="' + d + '" return dofile(SCEN_DIR .. "custom_taken.lua")'))
