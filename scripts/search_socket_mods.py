import sys,json,os
sys.path.insert(0,'pob2-optimizer')
from pathlib import Path
from pob2opt.chayula.client import read_files
inst=Path("C:/Program Files (x86)/Steam/steamapps/common/Path of Exile 2")
tools=Path(os.environ['LOCALAPPDATA'])/'pob2-chayula-audit/client-v1'
cols=["Id","Domain"]+[f"Stat{k}" for k in range(1,7)]
b,v,d,raw=read_files(inst,tools,(),[("Mods",tuple(cols)),("Stats",("Id",)),("BaseItemTypes",("Id","Name","Implicit_Mods"))])
S=[r['Id'] for r in raw['tables']['Stats']]
want={S.index(x) for x in S if x in ('local_extra_socket','local_has_X_sockets','local_item_benefit_socketable_as_if_helmet','local_item_benefit_socketable_as_if_boots','local_item_benefit_socketable_as_if_gloves','local_item_benefit_socketable_as_if_body_armour','local_item_benefit_socketable_as_if_shield','local_non_fox_idols_gain_additional_socketable_mods','local_item_max_sockets_+')}
M=raw['tables']['Mods']
out={}
for i,m in enumerate(M):
    for k in range(1,7):
        if m[f'Stat{k}'] in want: out.setdefault(S[m[f'Stat{k}']],[]).append((i,m['Id'],m['Domain']))
res={k:v[:6]+[len(v)] for k,v in out.items()}
# implicits of jewellery bases
imp={}
for bt in raw['tables']['BaseItemTypes']:
    for mi in bt['Implicit_Mods'] or []:
        m=M[mi]
        for k in range(1,7):
            if m[f'Stat{k}'] in want: imp.setdefault(m['Id'],[]).append(bt['Id'].split('/')[-1])
json.dump({'mods':res,'implicit_bases':{k:v[:4] for k,v in imp.items()}},open('.scratch/modsearch.json','w'))
