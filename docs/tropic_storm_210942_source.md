# Tropic Storm 210942 source inventory

Observed on 2026-11-12 in the installed WARNO directory at `D:/SteamLibrary/steamapps/common/WARNO`. Paths below are relative to that directory. SHA-256 values cover the complete archive or the decoded resource bytes, as indicated. This is an input inventory for the 210942 adapter. It does not establish that an edited campaign loads in WARNO.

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
