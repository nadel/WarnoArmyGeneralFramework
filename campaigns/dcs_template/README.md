# DCS campaign template

This is a simple 20-turn campaign on the Kacha–Sevastopol map, intended as the starting point for DCS campaign authoring.

- All 67 ground and helicopter formations are placed at the start. NATO reserves start around Kacha; Soviet reserves start around Sevastopol, Simferopol and Saky.
- All 8 air wings are available from turn 1 and remain available throughout the campaign.
- Unit compositions are preserved, including the existing difficulty-variant rosters. Each roster is instantiated once. Units start without fatigue, scripted losses or turn locks; ground formations retain their normal action-point recovery limits.
- There are no scripted events, decisions, reserve cards, delayed reinforcements, cinematics, aircraft withdrawals or Simferopol reinforcement deadline.
- NATO wins by capturing **Sevastopol**. The USSR wins by capturing **Kacha**, or by holding Sevastopol until the 20-turn limit. Either decisive capture ends the campaign immediately.
- **Belbek**, **Balaklava** and **Simferopol** remain supporting capture objectives. They do not unlock units or trigger events.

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

Create an independent campaign before changing its map:

```powershell
./.venv/Scripts/python.exe -B scripts/campaign.py clone campaigns/dcs_template campaigns/my_campaign --id my_campaign
```

Then validate and build the copy using the [getting started guide](../../docs/GETTING_STARTED.md). Native catalogs, prepared LevelBuild data and cooked textures are generated from the installed WARNO game and do not belong in this source folder. Start a fresh campaign after rebuilding; existing saves retain their earlier campaign state. Source validation is separate from in-game acceptance.

The geography and rosters derive from the Kacha V20 example, with corrected north-up geography. See `ORIENTATION_MIGRATION.json`, `ASSET_CREDITS.md` and the Wikimedia metadata before reusing artwork. The 810th brigade patch is an identity cue, not a verified 1989 insignia.
