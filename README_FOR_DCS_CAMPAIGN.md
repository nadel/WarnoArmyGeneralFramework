# General workflow
- generate the terrain you want to use
- copy a campaign to use as a baseline
- use scripts/identity_editor.py to give the copy a unique campaign ID, name, region, flags and descriptions
- use scripts/pawn_editor.py to edit the pawns in the campaign
  - both sides, air and ground
- use scripts/terrain_editor.py to load the map and campaign you want
  - make any relevant terrain cell type edits
  - add roads
  - place flags
  - place labels for any noteworthy points
  - place 1 airbase per side, all wings should be assigned to that airbase
  - save and export to the campaign
- use `./.venv/Scripts/python.exe -B scripts/identity_editor.py campaigns/dcs_template` to set the campaign ID and description flavor text
- use the skills/campaign-ai to update the AI tasks for the campaign
- with warno closed, use `.\scripts\Run-TestBuild.ps1 .\campaigns\<CAMPAIGN_FOLDER> artifacts/temp-build` to try to build and install the campaign
  - A successful build also writes `artifacts/temp-build/campaign_pawn_reference.json` before the install prompt. Keep this file with saves from that build; it contains pawn identities, deck topology, equipment/transport GUIDs and English labels for the SAV3 reader.
  - `build-result.json` records the reference path, fingerprint and file hash. Export failure stops the script before installation.
  - To regenerate from an existing build: `./.venv/Scripts/python.exe -B scripts/export_campaign_pawn_reference.py artifacts/temp-build`. The build's recorded compiler workspace and installed game must still be available during export; save parsing subsequently needs only the reference and parser. Optional `--workspace` and `--game` arguments support relocated build inputs.
  - The reference retains the example proof's format and schema version. Save decoding remains limited to the tested serialization-11 profile; exporting a reference does not establish compatibility with every save revision.



# Template
- use `campaigns/dcs_template` as the basis for creating a campaign in a new area for DCS
- future work to create `campaigns/dcs_template` copies with newly created map regions `campaigns/dcs_<map>_<map_subregion>_template` as a way to host multiple campaigns based on the same map regions.

# Terrain generation
- NEW 
  - ` ./.venv/Scripts/python.exe -B -m warno_ag geodata-import-nw-corner <region_name> "N 43°10.047’, E 040°26.556’"`
- TODO
  - research making maps at other scales to support larger campaigns, even if it means units can move rapidly
- OLD
  - Use the command: `./.venv/Scripts/python.exe -B -m warno_ag geodata-import-corners abkhazia "N 43°10.047’, E 040°26.556’" "N 41°52.617’, E 042°39.704’"`
    - use DKS or a similar tool to copy coordinates for a NW + SE corner (order doesnt matter), 3 degree limit for map size
    - grid should be 1.5km x 1.5km automatically
      - Existing warno campaigns appear to model the map using a 1.5km grid size (1.5x1.5)
    - grid must ALWAYS be 101 x 101 squares (it seems the built-in campaigns that are smaller will show the full map, but with a fenced playable area)


# Future campaign tooling TODO
- Expand the framework to support more than one airfield per side. The current campaign adapter enforces one airfield per side; this requires framework support as well as editor changes.
