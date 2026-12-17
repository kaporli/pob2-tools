"""Pinned static export and fresh-process verification. No combat certification."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import os
import xml.etree.ElementTree as ET

from ..domain.enums import Compatibility, Legality
from ..domain.identity import build_identity, item_identity, document_hash, build_hash
from ..evaluation import export_build, import_build
from ..evaluation.checkout import resolve_checkout
from ..evaluation.legality import ImportedState, LegalityValidator
from ..evaluation.roundtrip import diff_identity, at_schema_version
from . import sidecar

PIN = "ce566eac45ea8a86477f513c7ee65a1ebe60014e"


def require_pin(root):
    checkout = resolve_checkout(root)
    if not checkout.is_pinned or checkout.commit != PIN:
        raise ValueError("unverified engine pin")


def compatible(profile, build):
    if (profile.compatibility != Compatibility.VERIFIED or not profile.patch_id
            or not profile.patch_evidence_ids or not profile.compatibility_evidence_ids
            or profile.patch_id != build.declared_patch or profile.pob_commit != PIN
            or profile.pob_dirty_hash is not None or profile.catalog_hash != build.catalog_hash):
        raise ValueError("incompatible or unverified patch")


def check(before, after):
    changes = diff_identity(before, after)
    if changes:
        raise ValueError("semantic differences: " + ", ".join(d.path for d in changes[:10]))


def compare(build, items, xml, naming):
    restored = import_build(xml, naming, record_id="ch-roundtrip",
                            created_at="1970-01-01T00:00:00Z", catalog_hash=build.catalog_hash)
    if not restored.report.complete:
        raise ValueError("incomplete import")
    check(build_identity(build), build_identity(at_schema_version(restored.build, build.schema_version)))
    check({key:item_identity(v) for key,v in items.items()},
          {key:item_identity(v) for key,v in restored.items.items()})
    return restored


def fresh(root, xml):
    """Use a new interpreter for every native load. No shared Lua state."""
    root = Path(root).resolve()
    require_pin(root)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)
        (path/"input.xml").write_text(xml, encoding="utf-8")
        paths = [str(Path(__file__).resolve().parents[2]),
                 str(Path(__file__).resolve().parents[3]/"pob2-mcp")]
        env = dict(os.environ, PYTHONPATH=os.pathsep.join(paths))
        subprocess.run([sys.executable, "-m", __name__, str(root), tmp],
                       env=env, check=True, timeout=90, stdout=subprocess.DEVNULL)
        result = json.loads((path/"result.json").read_text(encoding="utf-8"))
    require_pin(root)
    return result


def _worker(root, tmp):
    from ..evaluation.worker import PobSession
    require_pin(root)
    path = Path(tmp)
    xml = (path/"input.xml").read_text(encoding="utf-8")
    session = PobSession({"pob_root": root})
    session.load_exact_build(xml)
    state = session.legality_state()
    state.pop("buildName", None)
    for k in ("allocatedNodes", "ascendancyNodes"):
        state[k] = sorted(state[k])
    levels = session.engine.eval_lua("""
        local out = {}
        for i,group in ipairs(build.skillsTab.socketGroupList) do
            for j,skill in ipairs(group.displaySkillList or {}) do
                local eff = skill.activeEffect
                table.insert(out, {group=i, index=j, id=eff.grantedEffect.id, level=eff.level})
            end
        end
        return out
    """)
    result = dict(state=state, effective=levels, skills=session.engine.call("get_skills"),
                  xml=session.engine.call("save_build_xml")["xml"])
    (path/"result.json").write_text(json.dumps(result, allow_nan=False), encoding="utf-8")


def inspect_native(root, build, items, naming, source_xml):
    compare(build, items, source_xml, naming)
    export = export_build(build, items, naming)
    if export.completeness != "complete":
        raise ValueError("incomplete export")
    before = fresh(root, source_xml)
    doc = ET.fromstring(export.xml)
    doc.find("Build").set("characterLevelAutoMode",
                          str(before["state"]["levelAutoMode"]).lower())
    xml = ET.tostring(doc, encoding="unicode")
    after = fresh(root, xml)
    for field in ("state", "effective", "skills"):
        check(before[field], after[field])
    if not after["skills"] or not after["effective"]:
        raise ValueError("empty native skills or effective levels")
    if not after["state"].get("calculated") or any(
            x.get("level") is None for x in after["effective"]):
        raise ValueError("missing effective levels or calculations")
    restored = compare(build, items, after["xml"], naming)
    return xml, restored, after["state"]


def bind(build, model, scenes):
    if build_hash(build) != build.build_hash or build.schema_version < 2:
        raise ValueError("unverified identity or support settings")
    return dict(build_hash=build.build_hash, catalog_hash=build.catalog_hash,
                patch=build.declared_patch, replay=sidecar.freeze(model, scenes))


def finalist(root, build, items, naming, source_xml, profile, catalog, model, scenes, saved):
    compatible(profile, build)
    if (build_hash(build) != build.build_hash or build.schema_version < 2
            or saved.get("build_hash") != build.build_hash
            or saved.get("catalog_hash") != build.catalog_hash
            or saved.get("patch") != profile.patch_id):
        raise ValueError("unbound sidecar")
    xml, restored, state = inspect_native(root, build, items, naming, source_xml)
    imported = ImportedState.from_wire(state, document_hash=document_hash(xml.encode()),
                                       build_hash=restored.build.build_hash)
    report = LegalityValidator(catalog=catalog, items=restored.items, imported=imported).validate(
        restored.build, profile)
    if report.legality != Legality.LEGAL or report.unknowns or report.violations:
        raise ValueError("legality not established")
    sidecar.verify(saved["replay"], model, scenes)
    return xml, report


if __name__ == "__main__":
    _worker(*sys.argv[1:])
