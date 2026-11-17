# General workflow
- generate the terrain you want to use
- copy a campaign to use as a baseline
- use `scripts/identity_editor.py` to give the copy a unique campaign ID, name, region, flags and descriptions
- use `scripts/pawn_editor.py` to edit the pawns in the campaign
  - both sides, air and ground
- use scripts/terrain_editor.py to load the map and campaign you want
  - make any relevant terrain cell type edits
  - add roads
  - place flags
  - place labels for any noteworthy points
  - place 1 airbase per side, all wings should be assigned to that airbase
  - save and export to the campaign
- use `scripts/identity_editor.py` to set the campaign ID and description flavor text
- use the skills/campaign-ai to update the AI tasks for the campaign
  - `use the skills/campaign-ai skill to update the ai tasking at <campaign ai.yaml file>`
    - add any specific instructions as necessary.
- with warno closed, use `.\scripts\Run-TestBuild.ps1 .\campaigns\<CAMPAIGN_FOLDER> artifacts/temp-build` to try to build and install the campaign
- Open WARNO, and start a campaign. Once started, save the campaign.
  - SAVE THE GAME FIRST, DONT DO ANYTHING ELSE
- from strategic_dcs, launch the WARNO Mapping Editor
  - map units 1:1
  - for any complicated units (ie, SAMS), create a specific rule for that type of platoon
- from strategic_dcs, create a WARNO campaign, and point to the saves/files created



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


# Tropic Storm update
- new build command: ./.venv/Scripts/python.exe -B scripts/campaign.py build ./campaigns/abkhazia_test --game 'D:/SteamLibrary/steamapps/common/WARNO' --output artifacts/tropic-storm7
$result = Get-Content artifacts/tropic-storm7/build-result.json -Raw | ConvertFrom-Json
.\.venv\Scripts\python.exe -B -m warno_ag full-install $result.package.bundle $result.package.config
.\.venv\Scripts\python.exe -B -m warno_ag full-status $result.package.config