# Portable campaign pawn reference

`scripts/campaign.py build` publishes `campaign_pawn_reference.json` beside
`build-result.json` after a successful verified campaign build.
`Run-TestBuild.ps1` uses this same build command before its install prompt.

The reference contains final native pawn/deck identities, equipment/transport
lookups and hierarchy. For a geographically authored world, it also contains
`georeference`: native world bounds, WGS84 bounds, raster origin and the native
scenario coordinate reference. The entire reference, including geography, has
a canonical fingerprint.

Geography comes from the matching retained `world-source/compiled/world.compiled.json`,
checked against `world-source.json`, the campaign's compiled map contract and
the verified world-bake report. The exporter records hashes and never reads
current authoring YAML to substitute for a retained build. Both northwest
and legacy southwest raster origins are retained explicitly. It uses the full
world extent, not the playable grid's potentially inset bounds.

To export a reference from an older retained build without rebuilding WARNO:

```powershell
.venv/Scripts/python.exe -B scripts/export_campaign_pawn_reference.py artifacts/my-build
```

Use `--workspace` and `--game` if their recorded paths have moved. Keep the
matching `world-source` folder with the build. The original selected output
reference remains intact if validation fails. Builds without geographic source
metadata still export the ordinary native lookup reference.

`strategic_dcs/warno/warno_io.py save` copies `georeference` into its army pawn
JSON. Campaign Bridge combines that metadata with the chosen MIZ terrain's
projection to place native save positions in DCS. Extraction needs no DCS or
framework files after the reference has been produced. A native save written
back through the tool permits only alive-boolean changes; geographic metadata
is preserved unchanged.
