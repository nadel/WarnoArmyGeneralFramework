# Pawn editor

Launch the desktop editor alongside the terrain editor:

```powershell
./.venv/Scripts/python.exe -B scripts/pawn_editor.py
```

Choose a campaign folder, such as `campaigns/dcs_template`, and a WARNO catalog folder, such as `artifacts/catalog-01`, then press **Open**. The catalog must contain `units.csv` and `packs.csv`. You can also open them from the command line:

```powershell
./.venv/Scripts/python.exe -B scripts/pawn_editor.py campaigns/dcs_template --catalog artifacts/catalog-01
```

An installed package supports `python -m warno_ag.pawn_editor`. The editor uses Tkinter and PyYAML; it needs a desktop display but no running game, compiler, or network connection.

Select **NATO / PACT** and **ARMY / AIR**, then select a battalion, company, or platoon in the tree. Air contains airplane battalions; helicopters remain in Army. All `battalions/*.yaml` files are loaded, with edits kept in each battalion's source file.

- Use **Add battalion**, **Add company**, and **Add platoon** to build the hierarchy. A company needs a selected battalion; a platoon needs a selected company.
- **Rename** changes the displayed English name. On save, battalion IDs follow `definition.name` in snake_case, with `_2`, `_3`, etc. to distinguish duplicates across the entire campaign. Company/platoon IDs remain unchanged. Names must fit the game's 30 UTF-16 character limit. Company and platoon properties include their HQ flag.
- **Copy / Paste** creates independent copies with unique IDs. For a company, select the destination battalion; for a platoon, select the destination company. Destinations can be in different battalions of the same coalition and Air/Army view. A battalion pastes into the current view. Copied air battalions also receive independent wing assignments. When a copied name begins with an ordinal (`1 Company`, `1st Company`, or `A Company`), paste uses the first unused ordinal among destination siblings with the same remaining name. The original numeric or letter style is retained: pasting `3rd Company` into an empty battalion yields `1st Company`. Battalion ordinals are checked within the current coalition and Army/Air view. Names without a leading ordinal are copied unchanged.
- **Remove** deletes the selected entry and its children. Removing a battalion also removes its wing, direct deployment/reinforcement entries, and their AI orders after confirmation. References in event effects or production cards must be removed from those campaign files first; the editor identifies them and prevents deletion until they are resolved.

The **Names / HQ** tab also shows **Strategic pawn** options when a battalion is selected. These edit country, pawn type, battle role, icon, aircraft role, map model, and optional artillery or anti-air support. Models display their English unit names and IDs. When the map model still uses the generated default, the editor follows the most numerous roster unit. Choosing a map model yourself keeps that choice. For a dedicated artillery pawn, set type to `mechanized`, battle role to `ground_support`, support kind to `artillery`, and a support radius. For anti-air, use `mechanized`, `auxiliary_support`, and `air_defence`. The radius is a strategic AP-scale coverage distance (greater than 0 and at most 1000), stored on the pawn as `strategic.support.radius_ap`. It does not come from the roster; tactical weapon ranges come from the units. Clear both support fields to remove support. **Advanced properties** also exposes the same support data and other optional metadata such as formations and initial state as YAML, preserving the organization children. Catalog-only legacy battalions need to be expanded to full authored definitions before opening.

**Action points** sets the pawn's normal AP and how much it recovers each turn. Choose a number from 0 to 12 to set `definition.initial_state.action_points`. Choose **Auto** to use 5 for artillery support or 12 for other ground battalions and helicopters. Fixed-wing aircraft use 4 AP. New deployments start with the pawn's configured AP. Existing deployments take their starting AP from `deployments.yaml`.

Use **Emblem** in the **Strategic pawn** section to select a token from the campaign's `emblems.yaml`. The selection saves as `definition.formation.emblem`; the blank option removes that override. Existing stock emblems remain selectable for their pawn. If a battalion has no formation, selecting an emblem creates one using its battalion ID and organization name, with `NA` for missing translations. Existing formation metadata is preserved. Emblems apply to battalions in both Army and Air, rather than individual companies or platoons.

Use **Search map models** above the model dropdown to match English names or unit IDs, ignoring case. It searches models from the selected battalion's coalition. Clearing the search restores all model choices. Searching preserves the current model, including when it is hidden from the results.

The **Air wing** tab appears in the **AIR** view. It edits a friendly airfield, arrival by turn or event/choice, optional withdrawal turn, and optional initial loss percentage. Event choices use zero-based indexes. Airfield positions and ground placement remain in the [terrain editor](TERRAIN_EDITOR.md). New air battalions initially use the first friendly airfield, if available.

Select a **battalion** to see its unique unit and transport pairs, with unit counts summed across all platoons and sorted from most to least. Select a **platoon** to view and edit its roster. Use the catalog's English names, search and category filter to choose units. Catalog results and transports are restricted to the current coalition. The CSV has no coalition column, so the editor uses the catalog's country suffixes (`US`, `SOV`, etc.); unknown suffixes are excluded. The catalog browser allows every category on each side, including drones used in ground rosters.

The **Nations** checkboxes show the ID suffixes present in the selected coalition's catalog, such as `NL` and `US` for NATO or `SOV` and `DDR` for Pact. All start checked. Check one or several nations to include them in both the catalog and transport dropdown; unchecking every nation leaves both lists empty except for the blank transport option. Nation choices are remembered separately for NATO and Pact while the editor is open, and combine with search, category, and the overall-force filter. Filtering preserves an existing transport selection even if its nation is hidden.

Check **Only units already in the overall force** to limit both the catalog and transport dropdown to units and transports used by the campaign's current rosters. This includes every battalion in every loaded force file, across Army and Air, while retaining the current coalition filter. Unused pack definitions and strategic map models do not count. The lists update as you edit the force; uncheck it to add a new unit type.

Choose experience (0–3) and the number of units (1–100), then press **Add unit to selected platoon**. The editor creates one unit per pack, so the unit count is also the pack count. Infantry, vehicles tagged `Unite_transportable`, and crew-served vehicles tagged both `Crew` and `Infanterie` require a transport. This includes weapon teams such as M60 7,62mm and PLAMYA 30mm, which the catalog classifies as vehicles. All other units are added without a transport, even if one is selected. The unit details show whether a transport is required. To edit an existing card, select it in the roster, adjust its settings, and press **Update selected roster unit**; the same transport rules apply. A matching pack is reused; otherwise an independent custom pack is added to `packs.yaml`. Shared packs are never modified in place.

Stock US and Soviet FOB packs appear in the unit picker as **FOB/FARP_US** and **FOB/FARP_SOV** when the selected WARNO catalog contains them. Search for `FOB` or `FARP`, select the entry, and add it to an army platoon. The editor offers only experience levels backed by stock packs and writes WARNO's `FOB_US_*` or `FOB_SOV_*` pack ID to the roster; it does not create a custom FOB pack. These entries are roster units, not map models. Existing stock FOBs can also be edited by count or removed.

Transport choices come from catalog packs, transport tags, and the campaign's existing custom packs. The tag `Unite_transportable` identifies a unit that needs transport, rather than a transport provider. This retains campaign-specific transports whose catalog rows have empty tags.

Use **Search transports** to find infantry transports by English name or unit ID. Search ignores case and combines with the force checkbox. The blank transport option remains available, and searching preserves an existing transport selection even when it is hidden from the dropdown results.

**Apply properties** applies the selected pawn's form. Pending pawn properties also apply when switching selections/views, copying, or saving; invalid properties keep the original selection. Unit settings apply through the Add/Update buttons. **Check roster** checks nonempty companies, platoons and units, pack references, friendly units, strategic properties, and wing availability. Empty organization entries can be saved as drafts.

**Save / Ctrl+S** writes into the open campaign. Previous versions of changed files are backed up under `backups/backup-01/`, `backups/backup-02/`, and so on, retaining their relative paths. `manifest.json` lists replaced and newly created files. Unchanged files retain their original bytes. Saves stage all outputs and restore previous files if replacement fails. Changes made by another editor, including terrain-editor changes, require reopening the campaign before saving. Close/Open prompts to save unsaved changes.

Saving also migrates existing battalion IDs to snake_case from the raw **`definition.name`**, rather than `name_text.en`. For example, `Naval Infantry Bn` becomes `naval_infantry_bn`. Cyrillic is transliterated, Latin accents are removed, and names beginning with a number receive a `bn_` prefix to satisfy campaign ID rules. Names with no remaining ASCII letters/digits use `battalion`. Deployment IDs are aligned as `dep_<battalion-id>` so the terrain editor's placement list uses the same readable names. AI `unit` links, deployment battalion links, air wings, reinforcements, event references, and production membership are updated together in the same backup/rollback transaction. Existing positions, orders, names and tactical pack IDs are retained. Reload the campaign in other open editors after saving renamed IDs.

Every save checks **all army battalions** in every loaded force file and adds missing entries to `deployments.yaml`, including older battalions and copies. New entries use matching coalition, unique `dep_<battalion-id>` identifiers, `position: [-1, -1]`, the pawn's configured AP, and 0 frozen turns. Fatigue starts at 0 unless the pawn definition sets it. Existing deployments and positions remain intact. The negative coordinates deliberately put these entries in the terrain editor's **Invalid placement** list on standard campaign grids. Load/reload the campaign there and place each battalion on the map before building. Repeated saves do not duplicate entries. Airplane battalions remain registered through `aviation.yaml`, rather than ground deployments. AI orders are left for campaign authoring; each ground deployment needs an AI order, and battalions assigned another arrival mechanism must have that setup reconciled before building.

New or renamed names receive `ru: NA`; new entries in the campaign's other configured language tables receive `NA`. Existing translations remain intact. Missing localization files are created with placeholder tables for French, German, Spanish, Polish and Chinese.

Saving rewrites changed YAML files and does not preserve their comments or formatting. Before building, run the existing campaign check to validate complete arrival rules, resource compatibility, aircraft-role restrictions, optional metadata, and the rest of the campaign.

```powershell
./.venv/Scripts/python.exe -B -m unittest discover -s tests -p test_pawn_editor.py -v
```

Desktop tests run with hidden Tk windows and skip when no display is available.
