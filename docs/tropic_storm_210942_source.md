# Tropic Storm 210942 source inventory

Observed on 2026-11-12 in the installed WARNO directory at `D:/SteamLibrary/steamapps/common/WARNO`. Paths below are relative to that directory. SHA-256 values cover the complete archive or the decoded resource bytes, as indicated. This is an input inventory for the 210942 adapter. It does not establish that an edited campaign loads in WARNO.

## Recognized Definition layouts and acceptance checks

The framework recognizes two Bruderkrieg Definition sources. `201602` is the pinned input for the existing authored campaign adapter. `210942` is a verified source archive. The adapter checks below cover Definition generation and native editor artifacts. Complete package validation and WARNO game testing remain in `tropic_storm_task_list.md`.

| Revision | Required archive SHA-256 | Required Definition resources | Scenario identity graph |
| --- | --- | --- | --- |
| `201602` | `5e872980e8a817346f8e66729624e6f80a6186b189b77b296515f937407c7999` | Five `.ndfbin` graphs and five `.tag` companions under `NDF/Scenarios/{kind}/CampagneStrat_Bruderkrieg.*`; kinds are `GDScript`, `MapConfiguration`, `ScenarioInfo`, `ScenarioLoader`, and `Trophy` | `TScenarioLoadInfo` in `ScenarioInfo` |
| `210942` | `03377d78686ccfedc314260a4de5e3fef0860851019936b313b3c03197c815d4` | Five `.txn` graphs, five `.txn.tag` companions, and five `.dbg` companions under `NDF/Scenarios/CampagneStrat_Bruderkrieg/`; names are `GDScript`, `MapConfiguration`, `ScenarioInfo`, `ScenarioLoader`, and `TrophyDef` | `TScenarioDefinition` and `TClusterLoadTransaction` in `ScenarioInfo` |

`GameResources.scenario(..., 'Definition')` selects the newest complete Definition archive. For Bruderkrieg, `warno_ag.scenario_layout.bruderkrieg_definition_layout` accepts it only when its revision directory, full SHA-256, EDAT v3 format, and exact resource path set match one row above. A different revision or archive hash raises `UnsupportedScenarioLayoutError` with the observed revision and hash. The full archive hash also pins the bytes of every graph and companion, including the classes listed here. The guard does not relax the 201602 hash to accommodate 210942.

`bruderkrieg_layout(resources, data_root)` returns a `ScenarioLayout` after the archive check. Its `resource_path(kind, companion)` maps the five logical graphs and their companions to either revision. `read_graph(resources, kind)` decodes the selected graph and checks the entry class counts, including `TScenarioDefinition` and the 210942 loader transactions. `bruderkrieg_source(resources, data_root)` reads the identity and map graphs from that layout. It requires `ScenarioInfo.Name` and `Path` to name Bruderkrieg, matching scenario and map GUIDs, `RootDatapackName` to equal `_2x2_CampagneStrat_2`, and both graphs to come from the selected Definition archive. The catalog, native importer, and `scripts/campaign.py` input preparation use this reader. The 210942 Details and `base.zip` identities below are recorded inputs; they are not yet an end-to-end build or in-game acceptance result.

## Definition

`GameResources.scenario('CampagneStrat_Bruderkrieg', 'Definition')` selects `Data/PC/210942/Scenarios/CampagneStrat_Bruderkrieg_Definition.dat`. The archive is EDAT v3, contains 15 resources, is 163,840 bytes, and has SHA-256 `03377d78686ccfedc314260a4de5e3fef0860851019936b313b3c03197c815d4`. All 15 resources below come from this archive. The resource paths share the prefix `NDF/Scenarios/CampagneStrat_Bruderkrieg/`.

| Resource after prefix | Decoded bytes | SHA-256 of decoded bytes |
| --- | ---: | --- |
| `GDScript.dbg` | 8,191 | `c8b26bdef6dd26aba03801450cf55c6add5eb9e6006365309d831eb72b3e5683` |
| `GDScript.txn` | 33,761 | `6866a8ebbc03f6e7f1c21a93f51e16a107ad395a4d338bf6767fbe5f7fa7a05c` |
| `GDScript.txn.tag` | 2,522 | `35b1f1720d70a2e44fb486a39c53dfde5b3673fd05836ab113f870860de2252b` |
| `MapConfiguration.dbg` | 97 | `154eae64532db185c67c0721484e6f5f6dec2050da619968482d8409704c3b5a` |
| `MapConfiguration.txn` | 945 | `5d57ff8c9b3afa9c2836eb7a9805a71bab445340e776586bf28ef44d751c9237` |
| `MapConfiguration.txn.tag` | 639 | `031b52572b550cbff8c767296b6078df3241e6e915a58eea79bae0fa9d893942` |
| `ScenarioInfo.dbg` | 234 | `d09cd745f6fb3183e401f00959987473616fed434f7f8a62370c5e3db4f8365f` |
| `ScenarioInfo.txn` | 1,630 | `3ea6b3cb4ae36ede5faaa4fd1fd8effbfa8e4ef419713d702c19c0e20f654303` |
| `ScenarioInfo.txn.tag` | 398 | `5e18f8567edf9093c6ffdc04f0d6b9a12d8752f74eaafe370cea663a8e3b68ee` |
| `ScenarioLoader.dbg` | 367 | `8bbb61bfd9b8c7e6649f4c23155a0b069eb0391397da5a490910379c7eccf379` |
| `ScenarioLoader.txn` | 2,416 | `d544476781dd667a2ae471bf081c428a89f43fdbff635327cd504f06adeaadfb` |
| `ScenarioLoader.txn.tag` | 498 | `bf8788c319d21f8120c94c9a6b9b7898193b3d6eec60723394b7f64bb7a99a58` |
| `TrophyDef.dbg` | 98 | `f7b146a8babac47aa646a566e0d8f3133a2cb2f13c76f6284078db1f0a097b34` |
| `TrophyDef.txn` | 446 | `1c5edbd7b58ce9adadf2624bafa55b805995f559a9062602ef26e5e05091230d` |
| `TrophyDef.txn.tag` | 378 | `aeec2b798926166e8979c2e154cb3b3d4d9f728e290de5ca4cdfd0404a868355` |

The installed 201602 Definition archive is a separate 122,880-byte source with SHA-256 `5e872980e8a817346f8e66729624e6f80a6186b189b77b296515f937407c7999`. Its inventory is not part of the 210942 contract.

## Effective Details

`GameResources.scenario('CampagneStrat_Bruderkrieg', 'Details')` layers the installed Details archives by revision and resolves nine resources. The `201602/210942` archive has zero entries, so every effective resource comes from an earlier layer. The archive paths below end in `Scenarios/CampagneStrat_Bruderkrieg_Details.dat`.

| Archive directory under `Data/PC` | Archive bytes | Entries | SHA-256 of archive |
| --- | ---: | ---: | --- |
| `193438` | 147,456 | 9 | `90fde3497387987389145b2959793ed169613799d6572c23d6535bfc7d47aedf` |
| `193438/197351` | 16,384 | 1 | `a01e404c1ec7b8f64f912bf23895685317576ea907f3917cf5bc131a475d3ef2` |
| `197351/201602` | 73,728 | 2 | `8deb7b08fcc9a58b35b2bff0f7ba52afaec1ee6dc64da13dee67837a4b218944` |
| `201602/210942` | 8,192 | 0 | `3f9653b0e35a76a2a05933c5335cdb1e81f9d2e736740c9008647ac0111ed559` |

| Effective resource | Source directory under `Data/PC` | EDAT version | Decoded bytes | SHA-256 of decoded bytes |
| --- | --- | ---: | ---: | --- |
| `AIZones.sav` | `193438` | 2 | 6,097 | `cff4df7545fcda9dc4d4ad13a89a6105cb2759c6cab1702ce3ca761b67597f16` |
| `CamPaths_LevelDesign.ndfbin` | `193438/197351` | 2 | 1,472 | `679fe3b6d01c4a305cddaa9e728fa3101b763adf69d75b1ddacb87fc875dffb2` |
| `Items.sav` | `197351/201602` | 3 | 29,446 | `84bb530aa25e7651d880096644aa43eed68888d19256267bb132edbc1acbb905` |
| `out/CommandZone.ndfbin` | `193438` | 2 | 174 | `1d63a6b6e7aa7a58c7db34673640334536ff73b37e82e66af2863bf2cb462cd5` |
| `out/DeploymentZone.ndfbin` | `193438` | 2 | 174 | `1d63a6b6e7aa7a58c7db34673640334536ff73b37e82e66af2863bf2cb462cd5` |
| `out/IAStratZone.ndfbin` | `193438` | 2 | 2,288 | `18bd81a9ae3600720bba8ab14c2e1e54ea162b8117b76fa866cf8c4186b9eae0` |
| `out/LevelDesign.ndfbin` | `197351/201602` | 3 | 27,354 | `806aec78e148c4770d79c57a5b68e0eafdfd62cf6744936e285ecbb533076d9e` |
| `out/MapStrategies.ndfbin` | `193438` | 2 | 1,170 | `c6873c001cfac59a16aad1ebbad327e313ef90b417594eed4ef4a0dfa1e7ad62` |
| `out/PlayableZone.ndfbin` | `193438` | 2 | 320 | `75287516f615253d9b62f17105d4ceb66bd7546c9855eaed89e6dd77164969ef` |

## ModGen base archive

`Mods/ModData/base.zip` is 8,953,693 bytes, has 4,916 entries, and has SHA-256 `facbbab4de61db93ac7067ba4cac928226096efd3a910efc878736ed73496188`. This matches `artifacts/modgen-201602-template/agf-template-receipt.json` in this workspace. The archive contains `GameData/Generated/Gameplay/TacticalUnits.ndf`; the receipt was made from this exact `base.zip` but names its extracted directory `modgen-201602-template`. That directory name does not identify the installed scenario layout.

## Official ModGen command

The installed `Mods/Utils/Scripts/GenerateMod.py` launches `WARNO.exe` with `-headless -generatemod <mod-name> -rootdata . CommonData:Clusters/Bootstrap/ClusterBootstrapGeneration.ndf`. The public package builder previously inserted `-c -` before `-generatemod`. A Windows build on 2026-11-14 stopped at generation with `Invalid command line: No such option: '-c'`, recorded in `artifacts/tropic-storm1/build/generation/stderr.log`. `warno_ag/editor_public_package.py` now uses the installed command. The local Linux `.venv` passed the 17 layout tests after this edit. The official generator has not been rerun with the corrected command, so this check does not establish a complete bundle or game behavior.

A later Windows build used the corrected command. Its `artifacts/tropic-storm2/build/generation/process.json` reports exit code 5 and `stderr.log` records WARNO's one-instance error. The desktop dialog log captured an unowned NDF parsing dialog from PID 13568 for `AGF_abkhazia/GraphicSettings.ndf`, while this build targeted `AGF_quantum_test`. This shows that another process was present during generation; it does not identify who launched it or prove that it remains running now. The builder now reports existing WARNO PIDs before setup and before each observed WARNO launch. It does not terminate them. Two focused process-guard tests passed with the Linux `.venv`; a complete Windows build and in-game test remain open.

The next Windows build, `artifacts/tropic-storm3`, reached NDF generation and stopped on nine unknown `TUIResourceTexture_Common` class declarations in `Generated/UserInterface/Textures/DivisionTextures.ndf`. Eight came from campaign emblems and one from menu artwork. The installed ModGen template declares its division textures as `TUIResourceTexture`. The emblem, menu, and event-image emitters now use that class. A fixture test staged all three resource types and checked their texture references and files; two tests passed with the Linux `.venv`. This checks generated source only. The official Windows generator has not completed since the change.

## How the inventory was checked

The repository's `ResourceSet.archive` read each EDAT directory. `ResourceSet.latest` selected the Definition, and `ResourceSet.layers` assembled the effective Details set. SHA-256 was computed from each installed archive and from each resource returned by `GameResource.read()`. Python's `zipfile` counted the `base.zip` entries. The inventory and hashes are recorded here; no game payload or generated archive was added to Git.

## Comparison with 201602

I decoded both installed Definition archives with `warno_ag.cndf.decode` and compared the five logical graphs by class and property sets, object values, exports, and imports. The 201602 source is the archive with SHA-256 `5e872980e8a817346f8e66729624e6f80a6186b189b77b296515f937407c7999`; the 210942 source is the archive identified above. Paths in the table are relative to each Definition archive. This is a source comparison, not an in-game test.

| Purpose | 201602 resource | 210942 resource | Objects, classes, properties, exports, imports (old to new) |
| --- | --- | --- | --- |
| Campaign actions and tags | `NDF/Scenarios/GDScript/CampagneStrat_Bruderkrieg.ndfbin` | `NDF/Scenarios/CampagneStrat_Bruderkrieg/GDScript.txn` | 1729 to 1709, 74 to 75, 206 to 197, 732 to 672, 16 to 17 |
| Map menu and strategic map identity | `NDF/Scenarios/MapConfiguration/CampagneStrat_Bruderkrieg.ndfbin` | `NDF/Scenarios/CampagneStrat_Bruderkrieg/MapConfiguration.txn` | 4 to 4, 2 to 2, 17 to 17, 0 to 0, 2 to 2 |
| Scenario identity and loader entry | `NDF/Scenarios/ScenarioInfo/CampagneStrat_Bruderkrieg.ndfbin` | `NDF/Scenarios/CampagneStrat_Bruderkrieg/ScenarioInfo.txn` | 5 to 11, 5 to 6, 12 to 15, 1 to 0, 0 to 0 |
| Details mount and scenario transactions | `NDF/Scenarios/ScenarioLoader/CampagneStrat_Bruderkrieg.ndfbin` | `NDF/Scenarios/CampagneStrat_Bruderkrieg/ScenarioLoader.txn` | 26 to 30, 16 to 15, 25 to 28, 4 to 3, 5 to 5 |
| Trophy definitions | `NDF/Scenarios/Trophy/CampagneStrat_Bruderkrieg.ndfbin` | `NDF/Scenarios/CampagneStrat_Bruderkrieg/TrophyDef.txn` | 5 to 5, 3 to 3, 7 to 7, 0 to 0, 0 to 0 |

`MapConfiguration` has the same decoded classes, properties, object values, two imports, and no exports in both revisions. Its map GUID is `5dfe3f4efe7e429588e525b2b6cf7263`, and `OrderToChainMission` remains 10. `TrophyDef` likewise retains the five decoded objects and all property values, including trophy and objective IDs 50 and 51. Their paths and resource bytes differ, so a patch still needs a 210942 path and a revision-specific source hash.

`ScenarioInfo` replaces `TScenarioLoadInfo` with `TScenarioDefinition`. The six identity fields keep their names and values, including the GUID, scenario name, category, and root datapack. The old `$/ScenarioInfo/CampagneStrat_Bruderkrieg` export is gone. The loader transaction now names `Scenarios/CampagneStrat_Bruderkrieg/ScenarioLoader.txn`, adds `Public`, and includes `CommonData:/Map/Template/ScenarioGameplayConstants.ndf`. Four more `TNDFTransaction` objects and two `TClusterLoadTransaction` objects bring the graph to 11 objects. Its imports remain empty. The old class and export checks cannot identify this graph.

`ScenarioLoader` keeps its five imports and the `Load`, `MapDico`, and `MapDialogDico` exports. The parent `$/ClusterMap/CampagneStrat_Bruderkrieg` export is gone. `TClusterMountAdditionalDatapack.Name` becomes `MountingPoint`; the mount still points to `Scenarios/CampagneStrat_Bruderkrieg_Details.dat`. `TClusterAddPythonPath` is removed. New `TClusterLoadTransaction` objects load transactions, including a `GDScript.txn` transaction with `Public` and `GenerateCRC` enabled and a scenario scripting directory. The camera and debug transaction names gain `.txn`. These loader dependencies need to survive campaign cloning.

`GDScript` retains 73 class names and 191 class/property pairs. `TGDDescriptorLaunchEffetStandard` becomes `TGDDescriptorLaunchEffetMap`, and a reachable `TGDDescriptorSetBattlegroundRegion` selects `Europe`. The three tag classes replace `GUID1` through `GUID4` with one `GameDesignAddonId` GUID. For all 656 tags with an export in both graphs, the new GUID equals the four old signed words encoded in big-endian order. `TGDDescriptorGereObjectif.BonusScoreMission` is absent in 210942. The new script imports `$/SoundSettings/SoundSettings_Default`; all 16 old imports remain. Of 732 old exports, 671 remain, 61 disappear, and one new `$/GDScript/SplashSoundDescriptor` export appears. Every retained export points to a different object ID. Removed exports include the named turn and score variables and `$/GDScript/partie_OTAN/Script/Launch_Main_Script_Sequence`.

The root export moves from object 282 to 284 and changes class as noted above. Following object references from each root reaches 801 old objects and 802 new objects. Reachable class counts are equal except for the root class replacement and the added battleground region action. Both graphs still have one reachable production action, two strategic AI controllers, two fixed objective actions, eight unit creation actions, and five end-game triggers. The three old campaign integers remain 12 turns and score targets 50 and 60 in the new graph; the reinforcement unlock remains 9. Both production actions import the same six NATO pawns, and both initial dates are 20 June 1989, period 2. These checks show retained source rules, but they do not prove identical game behavior.

### Existing edit preconditions

| Edit or check | Result on 210942 |
| --- | --- |
| `current_campaign.DEFINITION_SHA`, ten-entry archive check, and `NDF/Scenarios/{kind}/{name}.ndfbin` lookup | Fail. The new archive has a different hash and 15 entries under a different path scheme. |
| Map GUID, menu map fields, `OrderToChainMission=10`, and trophy IDs 50/51 | Values hold. They need new resource paths and pinned 210942 hashes. |
| Script turn, score, unlock, initial-date, and six-pawn production values | Values hold. The named turn/score and launch exports used by `patch_native` are missing, so the current edit traversal fails. The six pawn imports remain available. |
| `TScenarioLoadInfo.GUID` identity edit and ScenarioInfo export check | Fail. Use the verified `TScenarioDefinition` field and new transaction graph. |
| ScenarioLoader Details and dictionary string replacements | Source strings still occur. The mount property, transaction graph, resource path, and output validation need 210942 rules. |
| Script tag GUID edits, objective bonus field, and pinned object IDs in `current_campaign.py`, `bruderkrieg.py`, and campaign `profile.yaml` | Fail. The GUID field and objective property changed, and object 282 is now a sound descriptor. The pinned startup, kernel, score, and ending IDs also identify different classes. |

The 201602 adapter should keep its existing source hash, paths, classes, and checks. A 210942 adapter needs its own pinned contract, including the new loader dependencies and script GUID representation.

The current and authored Details builders now compose the four installed layers in the inventory above. The former first-layer path, `189668/193438/Scenarios/CampagneStrat_Bruderkrieg_Details.dat`, is absent from this installation. The pinned `193438` base contains all nine resources, including `AIZones.sav`; later overlays replace three of them. Direct current and authored Details builds succeeded with this input. Both 201602 and 210942 Definition layout tests still pass, but a complete 210942 candidate remains unverified.

The package registry check now requires the three dictionary sources to name the final campaign scenario exactly: `TROPHIES.csv`, `Scripting/Dialog.csv`, and `Scripting/Localization.csv`. It also checks all 24 language dictionaries and declarations. This rejects a package whose Definition and registry name different campaigns. The existing 201602 `artifacts/quantum1` candidate passed this check. The 210942 authored candidate passed the registry check but could not finish strategic map validation with an old map payload; the fresh build task must provide a matching map.

## Installed 210942 Core/MAPS source

The current shared archive is `Data/PC/201602/210942/ZZ_1.dat`, 878,977,024 bytes with SHA-256 `d5023d9f203232ca75c32bacb302e1cd221490ef4e2ecd137acbcd3b91610ca2`. It contains eight `Localisation/Localisation/Core/MAPS-<language>.dic` resources. Each parses into 1,517 key/value pairs. The old `AllPlatforms/Localisation/<language>/Localisation/Core/MAPS.dic` paths are absent from the effective current overlays. The 201602-era archive paths and resource hashes remain pinned in `LEGACY_VANILLA_MAPS`; `_vanilla_maps` uses them when the current archive is absent.

| Language | Current resource SHA-256 |
| --- | --- |
| DEV | `dcd7fc100b1802f1cd04b9216a41bd2e39d3ec8a43a00ca13a8636e96bfa21ea` |
| FR | `d56879ba2775761fba39db0d66b8bba34d1658e2a4226f0cc21e32036ec35b74` |
| GER | `29a45f3fa9b2dcc6528cf0a8b7f5c3e26826426c54fa6658a3c8f6a92878442c` |
| POL | `a76696af176f37d25a5eef2446c697cd9b3ea67a28d3dd70df4a0b6078bc7636` |
| RU | `c001e258b83fd5a39d06b1fcd0151163592981615030f286b0a2bb6f79b24b79` |
| SC | `5d37c7225b6c748a7c1e78da0013aed12ebb059498a4bd96cf5c71c7b3bcf585` |
| SPA | `7f69ab24ffa1463c1c2e440e5e638850e834d71b693cf540e78d6ca38a32b98c` |
| US | `0e03cf8107164ab7a125805b97f82e6cedd734bd55761abf59586a44c96874e0` |

`_vanilla_maps` checks the selected resource hash and parses its dictionary. `tests/test_vanilla_maps_layout.py` checks all eight installed resources, a changed hash, and legacy path selection. With `WARNO_GAME_ROOT=/mnt/d/SteamLibrary/steamapps/common/WARNO`, the local Linux `.venv` ran `python -B -m unittest discover -s tests -p 'test_*layout.py' -v`; 16 tests passed. Direct `assemble_current_candidate` calls using `artifacts/quantum1/build/official-output` and `artifacts/compatibility` produced separate 201602 and 210942 authored bases. `assemble_authored_candidate` reached strategic map publication and then failed with `Locally packed strategic map registration archives are missing` when given no map runtime. Reusing the old `artifacts/quantum1/build/world-bake/payload` instead failed because its scenery does not match the current campaign source. Neither run establishes a complete package or game behavior.

## Native snapshot and editor read review

`capture_native_campaign` stores the selected `ResourceSet` entries without constructing scenario paths. Its projection records the Definition revision, archive, and script path. The snapshot verifier checks every copied resource hash. A focused capture using each installed Definition preserved the 201602 `.ndfbin` and 210942 `.txn` script paths and their archive origins. This test used a small preview image and a Definition-only resource set; it did not run a full installed-game import.

`editor_native_script.py` previously constructed the 201602 GDScript path twice. The script browser now reads the path and hash from the captured projection, checks them against the manifest, and decodes the matching resource. The snapshot and direct-file entry points both read the installed 201602 and 210942 graphs. The test found 1,729 and 1,709 objects, respectively, and rejected a projection whose script hash did not match its captured resource.

The other snapshot readers examined here, including `editor_reference.py`, `editor_visuals.py`, `editor_scene_visuals.py`, `editor_strategic_visual.py`, and `native_world.py`, use resource scope and path entries or map resources. They do not construct a scenario `.ndfbin` path or look for `TScenarioLoadInfo`.

The native editor now reads the script path and hash from the captured projection. Its tag checks accept the four 201602 GUID words or the 210942 `GameDesignAddonId` field. The artifact builder and candidate verifier use the captured path, and the Definition clone preserves the 210942 `.txn.tag` and `.dbg` companions. The frozen adapter uses the pinned 201602 Bruderkrieg countdown donor from its explicit archive, then writes new tags in the selected source's GUID format. The 210942 frozen, startup AI order, and turn dialog adapters bind to pinned object IDs because the new script omits their old action exports. The 210942 turn dialog adapter reads the pinned maximum-turn variable at object 347 because that variable is no longer exported.

`tests/test_native_editor_layout.py` reads both installed Definitions. It checks a native Definition clone, frozen countdown graft, tag GUID, AI and turn adapter source chains, and a temporary no-edit native artifact build for each revision. With `WARNO_GAME_ROOT=/mnt/d/SteamLibrary/steamapps/common/WARNO`, the local Linux `.venv` ran `python -B -m unittest discover -s tests -p 'test_*layout.py' -v`; 14 tests passed. The artifact build test uses captured Definition and effective Details resources with a minimal editor plan. It does not exercise a complete campaign package, authored native edits through the editor UI, or WARNO runtime.

Evidence: `WARNO_GAME_ROOT=/mnt/d/SteamLibrary/steamapps/common/WARNO /mnt/c/DCS-Dev/strategic_dcs/.venv/bin/python -B -m unittest discover -s tests -p 'test_*layout.py' -v` passed five tests against both installed Definition archives. No full snapshot import, campaign build, or game test was run for this review.

## 210942 Definition graph edits

`current_campaign.edit_210942_definition(source)` accepts the pinned 210942 archive and changes its `GDScript.txn`. It checks the installed archive identity, the script resource hash, the turn and score values, the production unlock value, the six production imports, the native casualty flow, and the choice event shells. The operation keeps all 15 resource paths and the other 14 payloads. Its result is an intermediate source archive for the later cloning task, not an installable campaign.

The authored script compiler now accepts either verified script shape. `bruderkrieg_script_layout.py` checks the root class and each old object position used by the edits. In the 210942 graph, the root and first startup objects move by two positions; the later reachable objects used by the edits move by three. Tags use `GameDesignAddonId` in 210942 and the four `GUID` words in 201602. The two fixed 210942 objectives have no `BonusScoreMission` field, so the compiler checks its absence instead of writing one. The semantic verifier reads the matching positions and GUID field in each layout.

The local Linux `.venv` ran `test_*layout.py` with `WARNO_GAME_ROOT` set to the installed WARNO directory. Eight tests passed, including three new checks of the pinned object positions, GUID round trip, 210942 script edits, and unchanged companion payloads. A direct `compile_campaign('campaigns/abkhazia_test', 'campaigns/abkhazia_test/profile.yaml')` supplied one compiled campaign to `compile_authored_script` after the revision's source edits. Both 201602 and 210942 scripts passed the semantic contract with 14 initial groups, 14 AI orders, six flags, two reachable strategic AI controllers, no reachable stock content, and the configured victory result. A copy of that compiled input with one frozen deployment and frozen lifecycle version 5 also passed both revisions. These checks did not exercise a packaged campaign or WARNO runtime.

The compaction verifier now chooses the source revision from the release script root class. It builds the matching 201602 or 210942 authored Definition, selects the script path for the compiled campaign identity, and compares the compacted graph with that reference. The 210942 builder compacts `GDScript.txn` using the same roots and checks as the 201602 `.ndfbin` builder. This verifies object, import, export, and schema tables after remapping; it does not establish that the compacted transaction loads in WARNO.

## 210942 Definition cloning

`build_current_definition` accepts either pinned Definition archive. The 210942 path edits the verified script, changes the map and `TScenarioDefinition` GUIDs, renames the scenario and loader transaction paths, updates the Details mount and dictionary sources, and isolates menu text hashes. It retains the installed `_2x2_CampagneStrat_2` map root for the shared-map base candidate. `assemble_current_candidate` selects 210942 by default and accepts `definition_revision='201602'` for the older source.

The 210942 clone has five `.txn` graphs, five `.txn.tag` files, and five `.dbg` files under the renamed scenario directory. It preserves all ten companion payloads byte for byte. Its `ScenarioInfo` and `ScenarioLoader` clusters load the bundled `ScenarioLoader.txn` and `GDScript.txn` directly. The stock `ScenariosData:/CampagneStrat_Bruderkrieg` source paths remain in the transaction definitions and tags, but the direct load clusters do not regenerate those two transactions from source. Archive validation checks both direct references, the transaction paths and flags, both isolated GUIDs, the map root, script values, and the companion inventory.

`build_authored_definition` now uses 210942 by default. For the local `artifacts/tropic-storm1/compiled/campaign.compiled.json` input, it produced a 15-resource authored Definition with scenario `CampagneStrat_AGFd3ae66cf`, map root `AGF_quantum_test`, matching scenario and map GUIDs, and the campaign's menu texture and text hashes. `definition_identity_contract` checked the authored identity and retained 210942 loader dependencies. An explicit 201602 source produced a ten-resource authored Definition and passed the same identity contract. These were in-memory archive checks; no complete candidate or in-game run was performed.

`tests/test_authored_compaction_layout.py` compiles the local `campaigns/abkhazia_test` source, builds a prototype from each installed Definition, compacts its script, isolates the campaign identity, and verifies the release script against an authored reference from the same revision. The resulting 201602 script has 5,547 objects after removing 1,068; the 210942 script has 5,548 after removing 1,047. Both passed the script contract. With `WARNO_GAME_ROOT` set to the installed game and the local Linux `.venv`, `python -B -m unittest discover -s tests -p 'test_*layout.py' -v` passed 11 tests. No complete candidate or in-game test was run for this compaction change.

With `WARNO_GAME_ROOT=/mnt/d/SteamLibrary/steamapps/common/WARNO`, the local Linux `.venv` command `/mnt/c/DCS-Dev/strategic_dcs/.venv/bin/python -B -m unittest discover -s tests -p 'test_*layout.py' -v` passed ten tests. The two new clone tests checked both pinned layouts, script and archive contracts, byte-identical 210942 companions, and rejection of a missing companion or broken script loader path.

## Official ModGen 210942 output

The Windows `tropic-storm4` build completed official generation and cooking, then froze `Gen/NDF` output. Its six GFX/UI graphs are `.txn` files with `.txn.tag` and `.dbg` companions. The localisation registry is `Gen/NDF/Localisation/WarnoAGFEditorBuild7D05D4F6C151/DicoDef.txn`, and the resource pack uses the same nested layout. `Config.ini` reports `ModGenVersion = 210942` and six GFX/UI compatibility keys. The older frozen `quantum1` output instead has `.ndfbin` graphs, a flat localisation registry, and `ModGenVersion = 201602`.

`generated_ndf.py` now requires one complete GFX/UI output layout and checks the 210942 companions. `modgen_registry.py` locates the matching localisation registry. `modconfig.validate_modgen_layout` pairs the supported ModGen revision with the graph suffix and checks the six compatibility keys. The authored package readers and Pawn patcher use the selected graph paths. The local Linux `.venv` accepted both frozen outputs, passed 20 `test_*layout.py` tests, two `test_build_version.py` tests, and one `test_registry_identity.py` test. The first offline package attempt using the frozen `tropic-storm4` output and its baked map reached `pawn_strategy_contract`. That check expected `TStrategicMovementModuleDescriptor._ShortDatabaseName`, which the 210942 compiled Pawn graph omits. The named movement descriptors remain exported.

The Pawn strategy check now selects the compiler layout from the generated graph path. Both frozen outputs have one exported movement descriptor for each authored movement type. The 201602 graph also stores its name in `_ShortDatabaseName`; the 210942 graph omits that field. The check requires the expected export in both layouts and the name field in 201602. For airplane Pawns, it checks that the only compiled `TOrderConfigModuleDescriptor` is the referenced top object and that the referenced flags object is the sole flags module with `[5, 0]`. The 201602 order-config and flag names remain required. `tests/test_pawn_strategy_layout.py` passed four checks, including wrong-export and missing-name rejection, and the full layout suite passed 24 tests. Offline `package_authored_campaign` then reached `airfield_descriptor_contract`, which still expects `_ShortDatabaseName` on the 210942 position module. The bundle and game behavior remain unverified.

The airfield check now uses the generated graph layout. Both frozen Pawn outputs show the authored airfields and stock `Descriptor_Unit_TestAirport` referring to the same compiled position, link-team, and building modules. The 201602 graph keeps `_ShortDatabaseName` for those modules. The 210942 graph omits it; its position module has `InitialCollisionPlane = 1` and `InGeoDb = true`, its link-team module has no properties, and its building module has bounds `[-10, -10, 0]` and `[10, 10, 10]`. `aviation.py` checks the shared bindings in both layouts, the old names in 201602, and those exact properties in 210942. `tests/test_airfield_layout.py` passed four checks, including wrong-binding and changed-shape rejection. The full layout suite passed 28 tests with the local Linux `.venv`. Offline `package_authored_campaign` using the frozen `tropic-storm4` official output and baked map wrote a candidate and bundle at `artifacts/full-trials/f4252d3285800d39`. Independent artifact inspection, a fresh Windows package run, and in-game testing remain open.

## Offline bundle inspection

Independent inspection of the earlier `artifacts/full-trials/f4252d3285800d39` bundle found 202 payload files whose SHA-256 values match `bundle.json`. Its scenario Definition is EDAT v3 with five `.txn` graphs, five `.txn.tag` files, and five `.dbg` files. `ScenarioInfo.txn` names `CampagneStrat_AGFd3ae66cf` and map root `AGF_quantum_test`. Its GUID `cac87b70f24e5651ac811dd1e81e8155` matches `MapConfiguration.txn`. The loader transactions name the authored `ScenarioLoader.txn` and `GDScript.txn`, and the loader mounts `Scenarios/CampagneStrat_AGFd3ae66cf_Details.dat`. The Details archive contains nine resources. A later game test showed that this Definition tries to regenerate its loader from the missing retail `ScenariosData:/CampagneStrat_Bruderkrieg/Scenario.ndf` source.

The ModGen `DicoDef.txn` registry names three source CSV files under the authored scenario. All 24 corresponding dictionaries exist, and every non-DEV dictionary is declared. The US trophy, dialog, and localisation dictionaries contain 77, 151, and 140 entries; the authored `Quantum Test` title is present. `Config.ini` names `Quantum Test`, has its isolated local mod ID, and records ModGen revision 210942. The map Definition names `AGF_quantum_test`, its loader mounts the matching map Details archive, and the payload includes three map registration archives, three `DatasMap` archives, and seven cooked map textures. All 66 `Gen/DeclaredFiles.txt` references resolve to payload files; the eight generated `.txn` graphs have their `.txn.tag` and `.dbg` companions. No file path or declaration retains the RedLine source campaign name.

The local Linux `.venv` ran `verify_full_bundle` against this bundle and `/tmp/agf-tropic-storm4-airfield-tkh8iyae/package/compiled/campaign.compiled.json`; it passed the 202-file inventory and authored candidate contract. This inspection used frozen official output from the user's `tropic-storm4` Windows generation and offline package assembly. A fresh Windows end-to-end package run and WARNO runtime load remain untested.

## Fresh Windows build and pawn reference

The user's `tropic-storm5` Windows build completed official generation and cooking with exit code 0. The public package step verified a 202-file bundle at `artifacts/full-trials/e88b76c8b7fb9902` and wrote `build-result.json`. The final pawn-reference step failed because its exporter still requested `Gen/NDF/GFX/Pawn.ndfbin`; the candidate contains `.txn` graphs.

`scripts/export_campaign_pawn_reference.py` now validates the generated NDF layout and reads the actual Pawn, Deck, and Division paths. The local Linux `.venv` exported the sidecar from the existing build, with 27 definitions and 3,358 equipment entries. `build-result.json` records the Windows path to `campaign_pawn_reference.json` and its matching SHA-256. Fourteen focused exporter tests passed, and `verify_full_bundle` passed again against the Windows-built bundle with `WARNO_GAME_ROOT` set. The build is not installed, and WARNO runtime behavior has not been tested.

## Map registration failure after installation

The later `tropic-storm7` bundle installed, but WARNO reported that scenario `CampagneStrat_AGFd3ae66cf` could not load because map `AGF_quantum_test` did not exist. The installed mod contains the three map archives and lists them in `Gen/DeclaredFiles.txt`. Its `AGF_quantum_test_Definition.dat` was packed on 2026-11-06 and still has eight resources under `NDF/Maps/{MapConstante,MapDefinition,MapLoader,MapTextures}/` using `.ndfbin` and `.tag`. Its map identity graph uses `TMapLoadInfo`. The current installed stock map Definition has nine resources under `NDF/Maps/<map name>/` using `.txn`, `.txn.tag`, and `.dbg`; its identity graph uses `TMapDefinition`. The installed game generated `Gen/NDF/Maps/AGF_quantum_test/MapDefinition.txn` on 2026-11-14, but the packaged map archive retained the older bytes.

The `tropic-storm7` world-bake report records `reused_verified_local_bake: true` and no official map phases. The reuse check matched the map source and terrain but did not compare the packed map layout with the installed game. `public_world.py` now checks the newest installed stock map Definition before reusing a local pack. A mismatch runs official map generation, baking, and packing again. The payload and candidate validators check the matching revision, map name and size, Details mount, and baked-map archive references. A 210942 candidate cannot publish the old map archive; 201602 retains the old layout. Three focused tests against the installed map Definitions passed with the local Linux `.venv`. A Windows rebuild must show that the current DataPacker emits all nine transaction resources before the replacement bundle is installed or game behavior is claimed.

## 211352 hotfix

The installed 211352 Bruderkrieg Definition has the same SHA-256 hash as 210942, `03377d78686ccfedc314260a4de5e3fef0860851019936b313b3c03197c815d4`. All 15 resource payloads match. The stock `_2x2_CampagneStrat_2` map Definition also has the same hash in both revisions. The source selector accepts 211352 with the existing 210942 transaction layout checks. The authored Definition defaults to the 211352 archive, and the ModGen config validator accepts revision 211352 with `.txn` output and the six expected compatibility keys.

The local Linux `.venv` passed all 31 `test_*layout.py` tests against the installed game. `scripts/campaign.py check campaigns/abkhazia_test --game /mnt/d/SteamLibrary/steamapps/common/WARNO --output /tmp/agf-211352-check-20261117` completed and reported source revision 211352. Official Windows generation, map packing, bundle verification, and the in-game map load still need a fresh build after this change.

## 211352 map graphics source repair

The `tropic-storm8` world-generation dialog reported that `AGF_abkhazia/GraphicSettings.ndf` could not resolve `$/GraphicSettings/BricoGrass/Fulda`. The framework's generated `GraphicSettings.ndf` used that path. The installed stock strategic map instead uses `$/GraphicSettings/Grass/Fulda_Vegetation` for `BricoGrass`. `strategic_map_source.py` now generates the stock reference.

WARNO's map generation also reads local maps outside the campaign being built. Nine `AGF_*` LevelBuild directories in Saved Games had the identical old framework generated graphics file, including `AGF_abkhazia` and `AGF_quantum_test`. `scripts/repair_levelbuild_graphic_settings.py` changed only those nine pinned files and saved each original under `artifacts/levelbuild-211352-backup-20261117`. The other ten files in the local `AGF_quantum_test` source still match the `tropic-storm8` prepared source inventory; only `GraphicSettings.ndf` changed. Three focused tests passed with the local Linux `.venv`, including a comparison with the installed stock map. A fresh Windows build is still needed to run official map generation, packing, and bundle verification.

## DataPacker input paths after the 211352 rebake

The next `tropic-storm8` run completed official map generation, cooking, and baking. Its map-packing phase exited 1 because DataPacker resolved the framework's `ProgDir:/DataPacking/datapack_baked_map.ndf` argument as `File1:/datapack_baked_map.ndf` and could not open it. The file exists in WARNO's `Tools/DataPacking` directory. WARNO's `LaunchMapBaking.bat` passes `DataPacking/datapack_baked_map.ndf` and `../Gen/DatasMap/MapName.ndf` from the `Tools` working directory, and writes the three baked archives to Saved Games `Datapacks/Maps`.

Both framework map build paths now use those relative inputs and the official output directory. The map registration call also follows `LaunchDatapacking.bat`. The framework copies the baked archives from `Datapacks/Maps` into the candidate's `DatasMap` directory and ignores older copies left in Saved Games `DatasMap`. Six focused tests passed with the local Linux `.venv`, including the installed batch file inputs and source directory selection. A new Windows build must verify that DataPacker exits successfully and that the resulting map Definition has the current transaction layout.

## Mixed map Definition after official registration packing

The later `tropic-storm8` run completed official map generation, cooking, baking, baked-map packing, and registration packing. Its `AGF_quantum_test_Definition.dat` had 17 resources: nine current transaction resources and eight legacy `.ndfbin` and `.tag` resources. The eight legacy compiler files were dated November 6; the current transaction files were present under `Gen/NDF/Maps/AGF_quantum_test`. WARNO's registration packer includes both sets when both remain in `Gen`.

The user chose to clean all nine local `AGF_*` maps. `scripts/clean_legacy_map_outputs.py` verified each map's current and legacy identity, backed up 72 legacy generated files under `artifacts/legacy-map-output-backup-20261117`, and removed those files from WARNO's `Gen/NDF/Maps`. All 81 current transaction files remain. An offline copy of the `tropic-storm8` payload with only its nine current Definition resources passed `verify_native_world_payload`, including source file hashes, the strategic grid, height pixels, and cooked surface. The local mixed Definition still fails the reuse check, so the next Windows build will run official registration packing again. Runtime loading remains untested.

## Current baked map archive and recovered bundle

The next `tropic-storm8` run completed official generation, cooking, map baking, map packing, registration, ModGen generation, and asset cooking. The map Definition contained the expected nine transaction resources. Package assembly then rejected the main baked map archive because the 211352 baker added `Output/HighBuildingObjects.Kdt` and `Output/OcclusionInfo_ObjectsOnly.Kdt`. The archive contains those files plus the eight previously expected resources. `strategic_map_package.py` now requires that exact ten-resource set and maps ModGen revision 211352 to the verified 210942 map Definition layout.

The frozen candidate passed `validate_authored_candidate` and full bundle verification. The recovered bundle is `artifacts/full-trials/4a33656c0c08d6e2`, with 202 verified files and bundle ID `4a33656c0c08d6e2f3c50414e9243e35f5d40aa8d7d3ed92911b1f7afb7be57f`. The build reports record that recovery from the frozen candidate, and the captured pawn reference was exported from the retained compiler workspace. This validates the package offline. Loading and playing the campaign in WARNO remain to be checked.

## Missing ModGen sources in the installed bundle

The installed `tropic-storm8` campaign passed the earlier map lookup, then WARNO stopped during startup with `no writable component found: 'ZZ:/NDF/UI/BattleOrder.txn'`. The installed `BattleOrder.txn` matches the official 211352 ModGen output byte for byte. Its `.txn.tag` names four NDF source files, including `GameData:/Generated/UserInterface/BattleOrder.ndf`. The installed mod has no `CommonData` or `GameData` directory.

WARNO's `Mods/Utils/Scripts/CopyModGenData.py` copies `CommonData/**/*.ndf`, `GameData/**/*.ndf`, and GameData `.webm` files into the saved mod after copying `Gen`. The framework previously froze only `Gen` and `Config.ini`. `native_toolchain.py` now copies those official source file types from the compiler workspace and checks that every source named by a generated `.txn.tag` exists in the frozen output. Candidate validation repeats the source check for transaction builds. The preserved compiler workspace has all 462 distinct sources named by its eight transaction tags. The old `tropic-storm8` candidate fails the new check on its first missing CommonData source. The recovered bundle contains the required sources; a WARNO launch is needed to test whether they resolve the startup error.

The preserved compiler workspace still has all 11 post-generation source hashes recorded by the `tropic-storm8` build report. An offline copy of its 4,918 official source files passed all eight transaction-tag checks. This raises the bundle inventory to 5,120 files. The first bundle verifier spent over nine minutes walking that tree on the mounted Windows drive. `deployment.read_tree` now checks each directory and file once, while rejecting symlinks and Windows reparse points. Six focused tests passed, including path-escape checks and a 100-file inventory.

The recovered bundle is `artifacts/full-trials/5fac746f26931358` with bundle ID `5fac746f26931358fe286d1370c764fa8af5f791189046df62762181d2e17c88`. `verify_full_bundle` checked all 5,120 payload files and the authored campaign contract against `artifacts/tropic-storm8/build/package/compiled/campaign.compiled.json`; it exited successfully with the current framework fingerprint. WARNO has not loaded this recovered bundle.

## Current map datapack placement

After installing that bundle, WARNO reached the map loader and reported that it could not load any of the six `UserDatapacks:/Maps/AGF_quantum_test*.dat` paths. The installed mod held the three baked map archives in `DatasMap`, while its `MapLoader.txn` asks for them under `UserDatapacks:/Maps/` or `UserDatapacks:/Maps/PC/`. The local editor's `Saved Games/EugenSystems/WARNO/Datapacks/Maps` directory also contains those archives, but this did not satisfy the installed campaign's loader.

For the current transaction map layout, `strategic_map_package.py` now copies each staged baked archive into the mod's `Maps` directory as well as `DatasMap`. It requires the two copies to match and declares the `ZZ:/Maps/` paths. The 201602 layout keeps its prior inventory. Four focused tests passed, including one that publishes the real 211352 baked map and one that rejects the previous candidate. The recovered candidate passed full campaign validation. `artifacts/full-trials/581e5b92bfaf8167` passed `verify_full_bundle` with 5,123 payload files and bundle ID `581e5b92bfaf8167fa165e9a16449a4b7db3989164740c4d11184427465c0310`. WARNO has not loaded this bundle.

## Compiled scenario transaction loads

After the map datapack fix, WARNO reached the campaign loader and reported `file not found: ScenariosData:/CampagneStrat_Bruderkrieg/Scenario.ndf`. The current `ScenarioInfo.txn` uses `TClusterNdfTransactions` to regenerate the renamed `ScenarioLoader.txn` from that source. Retail WARNO has the compiled transaction but does not ship the NDF source. The scenario loader uses the same generation class for the authored `GDScript.txn` and names eight missing stock scripting sources in its tag.

The 210942 builder now changes those two clusters to `TClusterLoadTransaction`, each pointing to the transaction already packed in the Definition. `patch_210942_runtime_transactions` applies the same rewrite to an existing Definition archive. It changes only `ScenarioInfo.txn` and `ScenarioLoader.txn`, retains all ten companion payloads, and checks that both direct references target bundled transactions. The 201602 Definition path is unchanged. Four focused tests and all 33 layout tests passed against installed 201602, 210942, and 211352 Definitions. The recovered authored Definition passed the identity contract after the rewrite. Bundle `dca814f0f689d3b0` passed `verify_full_bundle` with 5,123 files and the current framework fingerprint. WARNO has not loaded the patched bundle yet.

## 212400 hotfix

The installed 212400 Bruderkrieg Definition (`Data/PC/212400/Scenarios/CampagneStrat_Bruderkrieg_Definition.dat`) is EDAT v3, 163,840 bytes, contains the same 15 resource paths under `NDF/Scenarios/CampagneStrat_Bruderkrieg/`, and has SHA-256 `9228cc22dd74566bbce3a6ef06c28caae29fcb8d917ee97e9a017a17b4e42920`. `GDScript.txn` (`6866a8ebbc03f6e7f1c21a93f51e16a107ad395a4d338bf6767fbe5f7fa7a05c`), `MapConfiguration.txn`, and `TrophyDef.txn` match 210942/211352 byte for byte. `ScenarioInfo.txn` (10 objects, down from 11) and `ScenarioLoader.txn` (28 objects, down from 30) drop the `Scenario/GFX/IAStrategic.txn` transaction, reducing `ScenarioLoader`'s `TClusterLoadTransaction` count from 4 to 3 while retaining `TScenarioDefinition`, the `ScenarioLoader.txn` / `GDScript.txn` transactions, Details mount, and dictionary sources. The `211352/212400` Bruderkrieg Details and `ZZ_*.dat` overlays have zero entries, so effective Details and `Core/MAPS` sources are unchanged. The 212400 stock `_2x2_CampagneStrat_2` map Definition retains the 9-resource `.txn` layout, `TMapDefinition`, and `UserDatapacks:/Maps/` mounts.

`scenario_layout.py` pins the 212400 archive hash and `ScenarioLoader` class counts (`TClusterLoadTransaction: 3`) while keeping 201602, 210942, and 211352 checks intact. `current_campaign.py`, `bruderkrieg.py`, and `authored_compaction.py` default to the 212400 Definition, and `modconfig.py` and `strategic_map_package.py` accept ModGen revision 212400 with `.txn` output. All 33 `test_*layout.py` tests passed against the installed 201602, 210942, 211352, and 212400 archives. Official Windows ModGen generation, map baking/packing, bundle verification, and in-game testing still require a fresh Windows build.
