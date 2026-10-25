# DCS campaign template

This is a simple 20-turn campaign on the imported Abkhazia map, intended as the starting point for DCS campaign authoring. The three objectives retain placeholder town names until the scenario is developed further.

- All 67 ground and helicopter formations are placed at the start: 33 NATO formations around **Blue town**, 17 Soviet formations around **Red town 1**, and 17 around **Red town 2**. Each starts in its own land cell, in friendly initial territory, on the connected native movement grid.
- All 8 air wings are available from turn 1 and remain available throughout the campaign.
- Unit compositions are preserved, including the existing difficulty-variant rosters. Each roster is instantiated once. Units start without fatigue, scripted losses or turn locks; ground formations retain their normal action-point recovery limits.
- There are no scripted events, decisions, reserve cards, delayed reinforcements, cinematics, aircraft withdrawals or capture deadlines.
- NATO wins by capturing **Red town 1** (`flag_r11c29`). The USSR wins by capturing **Blue town** (`flag_r24c40`), or by holding Red town 1 until the 20-turn limit. Either decisive capture ends the campaign immediately.
- **Red town 2** (`flag_r4c7`) is a supporting capture objective. It does not unlock units or trigger events.
- **Blue Airbase** and **Red Airbase** sit behind their respective objectives, with a clear, friendly 3×3 land-cell neighborhood. All ground placements avoid these airbase cells.

The authored terrain grid is 121×95 over `[0, 0, 1310720, 1310720]`; the profile uses the same dimensions and playable bounds. WARNO projects this onto its fixed 13,000-unit movement grid (101×101 here), so deployments use native cell centers rather than assuming the authored cells are native movement cells. `world.yaml` and `profile.yaml` both register `AGF_abkhazia`; the world reads `artwork/heightmap.png` and `artwork/surface.png`.

Edit these files to adapt the template:

| Change | Source |
| --- | --- |
| Duration, victory targets, briefing and AI policy | `campaign.yaml` |
| Unit rosters | `battalions/forces.yaml` and `packs.yaml` |
| Starting ground positions and readiness | `deployments.yaml` |
| Starting AI orders, all active from turn 1 | `ai.yaml` |
| Airfields and aircraft | `aviation.yaml` |
| Capture points, terrain, labels and routes | `map.yaml` |
| Visible terrain and scenery | `world.yaml` |
| Map adapter and campaign identity | `profile.yaml` |
| Translations | `localization.yaml` |

`events.yaml`, `reinforcements.yaml` and `production.yaml` intentionally contain empty lists. Cinematics and event-image manifests are omitted because this template does not use them. If you add events later, see the [YAML reference](../../docs/YAML_REFERENCE.md).

New non-English strings use `NA` placeholders, following the repository's localization policy. Translation entries retain required coalition markup so validation can still check them.

Create an independent campaign before changing its map:

```powershell
./.venv/Scripts/python.exe -B scripts/campaign.py clone campaigns/dcs_template campaigns/my_campaign --id my_campaign
```

Then validate and build the copy using the [getting started guide](../../docs/GETTING_STARTED.md). Native catalogs, prepared LevelBuild data and cooked textures are generated from the installed WARNO game and do not belong in this source folder. Start a fresh campaign after rebuilding; existing saves retain their earlier campaign state. Source validation is separate from in-game acceptance.

The rosters, formation IDs, force-list text, menu illustration and emblems still derive from the Kacha V20 example. Geographic unit names in those rosters have not yet been adapted to Abkhazia. The current terrain is the north-up Abkhazia import; `GEODATA.json` records its sources, while `ORIENTATION_MIGRATION.json` describes the historical Kacha migration. See `ASSET_CREDITS.md` and the Wikimedia metadata before reusing artwork. The 810th brigade patch is an identity cue, not a verified 1989 insignia.
