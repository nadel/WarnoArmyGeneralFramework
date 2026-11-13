# Tropic Storm: WARNO 210942 support

## Goal

Build and run a campaign against the WARNO 210942 native scenario layout while retaining verified support for the 201602 layout. Keep source validation, generated archives, and game testing tied to the layout they actually use.

This list tracks the framework work. Agents should update it in the same change as their code or investigation.

## Current state

- The installed 201602 Bruderkrieg Definition contains five scenario graphs at paths such as `NDF/Scenarios/ScenarioInfo/CampagneStrat_Bruderkrieg.ndfbin`.
- The 210942 Definition contains five `.txn` graphs under `NDF/Scenarios/CampagneStrat_Bruderkrieg/`, with `.dbg` and `.txn.tag` companions. The new `ScenarioInfo.txn` uses `TScenarioDefinition` and `TClusterLoadTransaction`; the old graph uses `TScenarioLoadInfo`. The script object count changed from 1,729 to 1,709.
- `GameResources.scenario(..., 'Definition')` selects the newest archive. `scripts/campaign.py` then requests the 201602 ScenarioInfo path, producing `KeyError: 'Missing game resource: NDF/Scenarios/ScenarioInfo/CampagneStrat_Bruderkrieg.ndfbin'`.
- The authored builder also pins the 201602 Definition hash, resource paths, graph classes, and script edit expectations. Fixing the first lookup alone does not establish 210942 compatibility.
- The `201602/210942` Bruderkrieg Details overlay has no resource entries. Check the full effective Details set before deciding whether its adapter needs changes.
- A separate catalog issue remains: `DCA_ZU_23_2_Reserve_SOV` is absent from the extracted tactical catalog. Resolve stale custom packs and their references in the target campaign before the final build.

Relevant starting points: `warno_ag/game_resources.py`, `warno_ag/native_campaign_source.py`, `scripts/campaign.py`, `warno_ag/current_campaign.py`, `warno_ag/bruderkrieg.py`, `warno_ag/campaign_identity.py`, and `warno_ag/native_editor_build.py`.

## Plan and task list

### 1. Establish the 210942 source contract

- [x] Record the installed 210942 Definition inventory and hashes, the effective Details inventory, and the relevant `base.zip` identity. Keep game data and generated archives out of Git. See `docs/tropic_storm_210942_source.md`.
- [x] Compare the five old and new graphs by resource purpose, classes, properties, exports, imports, and script behavior. Identify which existing edit preconditions still hold. See `docs/tropic_storm_210942_source.md` for the graph comparison and precondition table. Decoded both installed Definition archives with `ResourceSet.archive` and `cndf.decode`; checked all five graph pairs and verified that all 656 shared script-tag GUIDs match after conversion to the new field.
- [ ] Document the supported layout and its acceptance checks. Reject an unknown revision with a specific compatibility error rather than accepting it through a relaxed hash or path check.

### 2. Read the new layout

- [ ] Add a versioned way to locate logical scenario resources and recognize their expected graph classes. Preserve the 201602 path and class mapping.
- [ ] Update campaign catalog, source import, and `scripts/campaign.py` check/build input preparation to read the selected layout. Verify map name, scenario identity, and resource provenance.
- [ ] Review native snapshot capture and editor reads for assumptions about `.ndfbin` paths and `TScenarioLoadInfo`.

### 3. Generate a 210942 campaign

- [ ] Port the Bruderkrieg Definition edits in `current_campaign.py` and the authored script edits in `bruderkrieg.py` to verified 210942 inputs. Recheck every expected value, export, object position, and pinned hash against the new graphs.
- [ ] Update scenario cloning, GUID and name isolation, map root changes, menu data, and archive validation for the new paths and `TScenarioDefinition` graph. Retain the new loader dependencies and required companion resources.
- [ ] Review the native editor and frozen-unit adapters for source script assumptions. Add a 210942 adapter where those flows are part of the supported campaign workflow.
- [ ] Ensure the packaged Definition, Details, registry, and localisation resources refer to one consistent campaign identity and match the layout WARNO loads.

### 4. Verify behavior

- [ ] Add focused fixtures and tests for 201602 and 210942 selection, graph reading, edits, archive round trips, and clear rejection of unsupported layouts. Do not check proprietary game data into the repository.
- [ ] Run `prepare`, `check`, and `build` against the updated installation with fresh output directories. Record the command, report paths, and any new failures here.
- [ ] Inspect the generated archive and bundle independently. Confirm all required resources, identities, and references before installation.
- [ ] Test the built campaign in updated WARNO with a fresh save: startup, both sides where applicable, turn progression, battle entry/return, save/load, and victory or ending behavior. Record the game build and results.
- [ ] Update the author documentation and supported-version statement once the adapter and runtime checks pass.

## Instructions for agents

1. Claim a task by adding your name or agent ID and `in progress` beside its checkbox. Keep the task unchecked until its acceptance evidence exists.
2. In the same change as your work, update this file. Check off completed tasks, name the files changed, and add the command, test result, or inspected artifact that supports completion. For game tests, distinguish a successful build from confirmed in-game behavior.
3. Add a new checkbox under the relevant section when you discover required work. State the evidence that revealed it and any dependency on another task. Do not hide a new failure by broadening an existing checkbox.
4. If blocked, leave the task unchecked and record the blocker, the last result, and the next action needed. Another agent should be able to resume from the entry.
5. Keep 201602 and 210942 evidence separate. Do not change pinned hashes, expected values, or schema checks solely to make a test pass. Explain any intentional compatibility change.
6. Avoid overwriting another agent's uncommitted work. Coordinate ownership of files that several tasks touch, especially `current_campaign.py` and `bruderkrieg.py`.

## Progress log

| Date | Agent | Result and evidence | Next step |
| --- | --- | --- | --- |
| 2026-11-12 | Codex | Inspected the installed 201602 and 210942 Bruderkrieg Definition inventories and graph headers. Confirmed the changed paths, `ScenarioInfo` class, script object count, and empty 210942 Details overlay. No adapter code changed. | Establish the full 210942 source contract. |
| 2026-11-12 | Codex | Recorded the 210942 Definition archive and all 15 decoded resource hashes, the four Details layer archive hashes and nine effective resource hashes, and the installed `base.zip` SHA-256 in `docs/tropic_storm_210942_source.md`. Read the archives with `ResourceSet.archive/latest/layers` and verified every recorded hash against `/tmp/tropic-storm-inventory.json`; the `base.zip` hash matches the prepared template receipt. Changed only this task list and the source record. | Compare the five old and new graphs and verify edit preconditions. |
| 2026-11-12 | Codex | Compared all five decoded 201602/210942 Definition graph pairs and documented their purpose, class/property changes, imports/exports, loader dependencies, script reachability, and edit preconditions in `docs/tropic_storm_210942_source.md`. The map and trophy object values match; all 656 shared tag GUIDs match after converting four old words to the new GUID. No adapter code or game data changed. | Document the supported layouts and acceptance checks, then add versioned resource selection. |
