import sys
sys.path.insert(0, r"C:\Users\Elias\PycharmProjects\pob2-mcp")
from pob2mcp.engine import Pob2Engine
e = Pob2Engine(r"C:\Users\Elias\PycharmProjects\pob2-tools\runs\p12-dev")
d = r"C:/Users/Elias/PycharmProjects/pob2-tools/runs/campaign-excerpt/"
print(e.eval_lua('SCEN_DIR="' + d + '" return dofile(SCEN_DIR .. "campaign_rewards.lua")'))
