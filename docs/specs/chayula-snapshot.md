# Refresh a private Chayula character snapshot (#198)

PoB2 handles account access. This local command reads a saved export.
It never reads credentials or calls the account API. The project keeps
its own network entry points disabled under [D01](../decisions/D01-trade-access.md).

## Capture

1. Open a new build in the Path of Building Community PoE2 desktop client.
   Use Import/Export Build and the client's own account authorization.
2. Select the PoE2 realm, retrieve the character list and check the league,
   character, class and level. Import Passive Tree and Jewels, then Items
   and Skills for that same character. Verify both success messages.
3. Save as a new XML. Keep a separate trusted previous import for comparison.
   Both exports must be PoE2 Monk builds with Acolyte of Chayula selected.
4. Choose a private, local output directory outside version control.
   From the checkout with the project environment active, run PowerShell.

```powershell
$env:PYTHONPATH = "$PWD/pob2-optimizer;$PWD/pob2-mcp"
$out = Join-Path $env:LOCALAPPDATA 'pob2-chayula-audit/snapshots'
python -m pob2opt.chayula.snapshot $newXml $previousXml $out
```

The two inputs must be distinct files. A matching lastCharacterHash catches
selection mistakes. This is a name hash supplied by the file. It cannot
establish ownership, character continuity across renames, the time of the
last server request or whether the XML was edited. The two imports can
observe different moments. Refresh both if the character changed during import.

## Result and integrity

The output gives the level and counts of tree IDs, item records and
nonempty skill groups. The SHA-256 of the exact source XML names the
snapshot directory. Keep it private, including its identifier.

* source.xml preserves the original bytes, including any notes.
* character.json holds schema chayula.snapshot/1, sha256 and the character
  projection from [inputs.py](../../pob2-optimizer/pob2opt/chayula/inputs.py).
  Retain item slot markers, attribute choices and skill sources. Granted
  skills can also appear alongside linked groups. Node IDs include starts.
  Raw counts alone do not measure spent points or independent skill slots.

Repeating a capture verifies both files byte for byte and reports created
as false. A changed XML creates a new directory. On error the CLI returns
2. Check identity, active sets, tree, equipment, gems and output permissions.
For an incomplete directory, tampering or a changed parser, preserve the
previous files and rerun into a fresh private destination. Use trusted XML
and a directory only your user controls. Never commit snapshots or credentials.

The importer checks for a usable tree, equipped item and gem group. It
does not certify every slot, reservation, in-game toggle or patch. A save
does not establish inventory, currency or quest state. This capture is
separate from the [frozen cases](chayula-inputs.md) and grants no sign-off.
Run the offline checks with synthetic fixtures.

```powershell
python -m pytest -q tests/unit/test_chayula_snapshot.py tests/unit/test_chayula_inputs.py tests/unit/test_p05_legacy_quarantine.py
```
