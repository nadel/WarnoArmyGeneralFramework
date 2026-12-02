---
name: warno-battalion-authoring
description: Proposes and authors ground battalion rosters for fictional late-1980s WARNO Army General campaigns. Use when asked to create, revise, or review a battalion, its companies and platoons, or an army's equipment patterns.
---

# WARNO Battalion Authoring

Present a plain-text roster proposal and its equipment exemptions for approval before writing campaign YAML. Use a fictional late-1980s setting. Default to US equipment for NATO and Soviet equipment for PACT, including transports and strategic map models.

## Read the campaign

1. Identify the target campaign, coalition, battalion type, game role, intended strength, and whether the request includes deployment or arrival. Infer routine choices from the campaign and state them in the proposal.
2. Read `campaign.yaml`, `battalions/*.yaml`, and `packs.yaml`. Check the relevant deployment or arrival files for integration. Use the [Syria Regional example](../../campaigns/syria_regional_example/battalions/forces.yaml) as a reference for line battalions, attachments, and specialist batteries.
3. Identify existing equipment patterns for formations with similar jobs. Use those patterns to judge cohesion and explain meaningful differences such as BTR-80 versus BMP-1.

## Look up equipment by nation

- Use the target game build's `units.csv` and `packs.csv` to derive nation-filtered lists on demand. Consult only the relevant list for each roster: US for NATO or SOV for PACT by default. Check another nation's list when investigating a specific exemption. For a pack, check the nation of both its tactical unit and its transport.
- Use `UnitCatalog` from `warno_ag.pawn_project` to filter locally. `catalog.search(side, mode='army', nations=[nation], text=query, include_stock_fobs=True)` narrows by name or ID. For a role search, filter by relevant categories or tags and inspect a short set of candidates. Look up packs only for the shortlisted units and transports. Keep full catalog contents out of the conversation.
- Search the full relevant national list for each role. Give unused equipment equal consideration when it fits the fictional late-1980s setting, the intended gameplay role, and the army's equipment pattern. Use prior rosters as context for those choices. Keep sister battalions consistent when they are meant to share a design.

## Build the battalion

- Put command, air defense, logistics and supply, reconnaissance, and artillery or mortars in one HQ company. Use actual command and support packs. The `hq` flag sets the hierarchy. Like battalions in the same army should generally have identical HQ rosters. Build distinct HQ profiles for different battalion types.
- Default to four identical line companies. With an attachment, use three identical line companies and one attached company of a different type. Name the attachment's parent formation and follow its equipment pattern, such as an armor regiment's tank company attached to a motor rifle battalion.
- Specialist battalions field their specialty in their main companies or batteries as well as in the battalion HQ. Give any proposed departure from the usual structure a short reason.
- Look up platoon `units[].type` in the stock or campaign custom **pack** list. Verify the tactical unit, transport requirement, transport compatibility, experience, and units per pack. Reuse an exact pack when possible. Add a new custom pack for a changed combination to protect other rosters that share the original. Use existing stock FOB packs where applicable.
- Review the strategic type, battle role, map model, icon, support coverage, and starting and recovery AP. Organic artillery or AA belongs in the tactical roster. Dedicated artillery and AA both use strategic type `mechanized`. Pair `ground_support` with `artillery` and `auxiliary_support` with `air_defence`. Choose coverage for the target map scale, and disclose any stand-in whose displayed name or model differs from the intended equipment.

## HQ support strengths

Use these relative strengths to size the HQ company's organic support. **0** is no dedicated units, **1** is a small detachment, **3** is standard, and **5** is a defining strength. Choose exact quantities for the campaign. Specialist main companies contribute additional capability.

| Battalion type | Logistics | AA | Recon | Artillery |
| --- | ---: | ---: | ---: | ---: |
| Light infantry | 2 | 2 | 4 | 1 |
| Mechanized infantry | 3 | 3 | 3 | 3 |
| Motorized infantry | 4 | 3 | 3 | 2 |
| Armor | 2 | 2 | 2 | 1 |
| Armored cavalry | 2 | 3 | 4 | 3 |
| Recon | 1 | 1 | 5 | 0 |
| Air defense | 3 | 5 | 2 | 0 |
| Tube artillery | 4 | 1 | 2 | 5 |
| Rocket artillery | 4 | 1 | 2 | 5 |
| Logistics | 5 | 2 | 0 | 0 |
| Command | 4 | 3 | 3 | 3 |

## Unit Experience
- Use 2 as the default experience level.
- If user guidance indicates "reserve", "territorial guard", "national guard", etc. then use 1 for the front-line units and 2 for the HQ and support units.
- If user guidance indicates "elite", "veteran", or "special forces" then use 3 for the front-line units and 2 for the HQ and support units.

## Present the initial proposal

- Give the battalion names, coalition, nation, and game role. Show each distinct roster as an indented battalion → company → platoon → unit hierarchy. Use in-game unit names, experience, and actual quantities (`count × number`). List transport quantities separately. Include the strategic settings and planned deployment or arrival when in scope.
- Expand identical battalions, companies, or platoons once. List the names of formations sharing the roster, give the repetition count, and call out differences explicitly. Distinct battalions receive separate campaign IDs even when they share a roster.
- Include an **Exemptions requested** section in the first proposal. For each unit, transport, or visual outside the coalition's default equipment, give its exact catalog identity, affected formations, reason, and closest verified US or Soviet option. State when no suitable default option exists. Write **None** when the proposal requires no exemptions. Label any unresolved catalog lookup before presenting the proposal.

### Example proposal excerpt

```text
1st and 2nd Motorized Infantry Battalions | PACT / SOV
Shared roster per battalion
  HQ Company ×1
    [Command, AA, supply, recon, and mortar platoons with equipment]
  Motor Rifle Companies A–C ×3 | identical
    Company HQ ×1
    Motor Rifle Platoon ×3 | 3 rifle squads and 3 BTR-80s per platoon
  Attached Tank Company ×1 | from 2nd Tank Regiment
    [Distinct company and platoon roster]

Exemptions requested | None
```

## Apply and verify

1. After approval, write the agreed roster to `battalions/*.yaml` and any new packs to `packs.yaml`. Verify campaign-wide battalion IDs, scoped company and platoon IDs, nonempty rosters, coalition and country membership, known references, and the 30 UTF-16-unit limit for short OOB names. Use `NA` for required new translation placeholders and preserve existing translations.
2. For a campaign-integrated battalion, use exactly one approved appearance mechanism. A starting deployment requires a valid position and an AI order linked by deployment ID. Review starting AP alongside normal recovery AP.
3. Run the existing Pawn Editor roster validation against the local catalog and the campaign source compiler for integrated changes. Report the files edited, any approved exemptions, and which checks passed or were blocked.

See the [roster recipe](../../docs/recipes/03-rosters.md), [support recipe](../../docs/recipes/04-support.md), [readiness recipe](../../docs/recipes/08-readiness.md), [Pawn Editor guide](../../docs/PAWN_EDITOR.md), and [campaign checks](../../docs/GETTING_STARTED.md#6-check-without-running-warno).
