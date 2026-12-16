# pob2-tools

A local Path of Exile 2 build optimizer in development. The aim is to find playable builds that clear maps quickly, handle bosses and fit an inventory and budget. A player should be able to see what each upgrade buys, what it costs and which mechanics could change the result.

**[Project hub and scope review](https://github.com/kaporli/pob2-tools/issues/23)** · [Documentation](docs/README.md) · [Mapping milestone](https://github.com/kaporli/pob2-tools/milestone/7) · [Setup](#setup)

## What works today

The Windows bridge drives a separate Path of Building 2 checkout. The repository includes catalog and legality tools, offline tests, Flicker fixtures, bounded Dreamer comparisons and an Eclipse resource model. The Dreamer runner compares supplied alternatives. It cannot yet discover a complete optimal build from scratch. No gameplay validation or global optimum is claimed.

| Question | Start here |
|---|---|
| Why optimize mapping and bossing separately? | [Product direction](docs/decisions/D09-mapping-first.md) |
| What did the level 31 experiment miss? | [Dreamer's Wrath](docs/benchmarks/dreamers-wrath.md) and [passive search audit](docs/architecture/autonomous-search.md) |
| What is the long-term role of PoB? | [Architecture](docs/architecture/autonomous-search.md) |
| How are assumptions and verification handled? | [Model evidence](docs/decisions/D08-model-based-evidence.md) and [test manifest](tests/MANIFEST.md) |

## Packages

| Package | What it is | Entry point |
|---|---|---|
| [`pob2-mcp`](pob2-mcp/) | ctypes bridge to PoB's headless engine, exposed as an MCP server; also a PoE2 trade client and GGG OAuth helper. | `pob2-mcp` |
| [`pob2-optimizer`](pob2-optimizer/) | Search layer on top of the bridge: enumerates skills/supports/companions, scores single-target vs clear ("concentration" model), and ranks upgrades. | `pob2opt` |

## Setup

Requires **Python 3.10+** and a **Windows** environment (PoB's `lua51.dll` is a
Windows build; the ctypes bridge uses `os.add_dll_directory`).

```bash
# clone with the PoB submodule
git clone --recurse-submodules https://github.com/kaporli/pob2-tools.git
cd pob2-tools
# or, if already cloned:  git submodule update --init

# install both packages (editable)
pip install -e ./pob2-mcp
pip install -e ./pob2-optimizer
```

**Pointing at PoB.** By default the tools use the `external/PathOfBuilding-PoE2`
submodule. To use a different checkout, set:

```bash
export POB2_ROOT="/path/to/PathOfBuilding-PoE2"   # must contain runtime/lua51.dll and src/
```

## Usage

```bash
# legacy phase runner for an imported build
pob2opt all --level 90 --out runs/mybuild --build "C:/…/Builds/My Build.xml"

# run the MCP server (for use from an MCP client)
pob2-mcp
```

Offline development needs no trade credentials. See [source capabilities](docs/decisions/D02-source-capabilities.md) before relying on live providers.

## Development

```bash
LOCK=requirements/lock-py312-win_amd64.txt   # or lock-py310-win_amd64.txt
python -m venv .venv
source .venv/Scripts/activate                 # Git Bash on Windows
python -m pip install --upgrade pip setuptools wheel  # unpinned bootstrap tools
python -m pip install --no-deps -r "$LOCK"
python -m pip install --no-deps --no-build-isolation -e ./pob2-mcp -e ./pob2-optimizer
python scripts/lock_dependencies.py --check

python -m pob2opt.cli doctor --json          # what can this machine do?
python scripts/generate_schemas.py --check   # schemas/v1 matches domain/records.py
python -m pytest tests/unit                  # offline; no PoB, no network
python -m pytest -m engine -ra               # needs a PoB checkout, else skips
```

`doctor` exits `0` when every blocking check passes and `3` when a missing
dependency blocks something; `summary.blocked_capabilities` says which. Test
groups, markers, prerequisites and recorded results are in
[`tests/MANIFEST.md`](tests/MANIFEST.md).

Engine tests skip with a reason when no PoB runtime is configured. **A skip is
not a pass** — no gate that needs real engine behaviour may be accepted from a
run where they skipped.

## Data handling

Keep local game files, account data, private build exports, trade responses and credentials outside commits. The default PoB submodule is pinned. Reproduce the Dreamer benchmark using its separate documented revision without changing that pin.
