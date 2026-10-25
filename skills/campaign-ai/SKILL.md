---
name: campaign-ai
description: Rebuilds a WARNO Army General campaign's ai.yaml with militarily plausible orders for both sides' starting pawns and adds routing waypoints when needed. Use when asked to generate, replace, or repair campaign AI plans from forces, objectives, geography, and scenario details. Refuses off-board arrivals and reinforcement planning.
---

# Campaign AI

Generate a coherent operational plan for every starting deployment on both sides, prioritizing military plausibility. Treat existing `ai.yaml` orders as obsolete; rebuild them from current campaign facts rather than preserving their intent.

## Scope

- Write only the selected campaign's `ai.yaml` and, when routing requires it, its `map.yaml.waypoints`. Preserve every other map section and existing waypoint referenced elsewhere. Do not change campaign policy, forces, deployments, victory rules, schedules, or localization.
- All supported pawns must already be in `deployments.yaml` at campaign start. An on-board reserve or a temporarily frozen deployment is supported; a formation that must arrive or be spawned is not.
- Refuse off-board reinforcement, production-card, and event-spawn planning, even if scheduled for turn 1. Inspect scheduled/conditional aviation availability too; aircraft available unconditionally on turn 1 remain outside this deployment-order table and keep their existing aviation behavior.
- If unsupported arrivals are configured, stop before editing. Explicitly say this skill supports campaigns starting with all orderable pawns on the board, list the affected IDs and source fields, and propose that the author resolve the arrival configuration separately. Do not silently ignore arrivals, move them onto the board, or generate a partial plan.
- When an important fact is unclear, state the uncertainty, propose an assumption and concrete action, and wait for agreement or an alternative before writing dependent changes. Reading and drafting unaffected parts may continue. Silence is not agreement.

## Inspect the campaign

1. Resolve the user-specified campaign directory or `campaign.yaml`; ask which campaign only if it cannot be determined. Find the repository root containing `warno_ag/authoring.py`, and honor applicable `AGENTS.md` instructions.
2. Read `campaign.yaml`, `deployments.yaml`, `map.yaml`, `profile.yaml`, `battalions/*.yaml`, and available campaign briefings/README. Read `packs.yaml` and local catalog data as needed to resolve actual equipment. Inspect `reinforcements.yaml`, `production.yaml`, `events.yaml` including choice effects, and `aviation.yaml` for unsupported appearances before planning.
3. Read [planning.md](references/planning.md) for force assessment and route decisions. Consult the repository's `docs/YAML_REFERENCE.md` sections 6–7 and `docs/recipes/10-objectives.md`; use current `warno_ag/authoring.py` for accepted fields. Relevant mechanics live in `warno_ag/ai_control.py`, `warno_ag/refresh_ai.py`, and `docs/recipes/08-readiness.md`.
4. Build an inventory keyed by deployment ID: battalion, side, position, actual composition and role, strength/losses, fatigue, current/normal AP, locks, and support capabilities. Names, icons, and visuals alone do not establish combat capability. Keep battalion IDs distinct from deployment IDs.
5. Establish each side's decisive objectives, scoring priorities, time limit, initial ownership/front, secure rear, approaches, and threats. Use actual coordinates and map/terrain contracts; do not infer cardinal directions or passability from array order, a place name, or a straight-line distance.
6. Inspect existing AI policy and event effects on deployed pawns. Identify phase overrides, native-controller sides/exceptions, recapture rules, cooperation, route/radius behavior, and readiness changes that affect the proposed plan. Existing `ai.yaml` is junk; policy in other files is still active. If it defeats the plan, explain the exact field, propose a resolution, and wait. Do not edit `campaign.yaml` or promise a new `ai.yaml` bypasses those settings.

## Plan and write

- Form each side's operational concept before assigning individual missions: main effort, protection of decisive objectives, supporting effort, and a credible on-board reserve where forces allow. Give every pawn a useful role; avoid an undifferentiated rush at one objective.
- Account for relative capability, distance, terrain, readiness, support coverage, and the campaign deadline. Do not invent reinforcements, intelligence, triggers, supply chains, engagement guarantees, or engine features.
- Use routes and mission starts only for behavior the allowed files can express. A delayed `start_turn` does not create a defensive mission before that date or an enemy-triggered reserve release. A route is not a dated phase schedule. If essential behavior needs another file, explain the limitation, propose a simpler plan within scope or a specific scope change, and wait for the user's decision.
- Replace the complete order list in deployment order for a reviewable diff. Include both sides and exactly one order for every deployment, including support units, reserves, and locked formations. Exclude undeployed battalion definitions and aviation wings without deployment IDs.
- Reuse suitable declared flags/waypoints; add only necessary invisible waypoints. Use unique lowercase IDs and native coordinates inside the effective playable bounds (`profile.strategic_map.playable_bounds` when present, otherwise `profile.bounds`) on credible approaches. Keep existing waypoints unchanged unless the requested plan requires a change and all consumers have been checked; never break references outside `ai.yaml`.
- New waypoints contain only `id` and `position`; they need no names or localization. If a separately authorized change requires localized fields, use `NA` in every required language rather than adding translations.

## Output contract

```yaml
schema: 1
orders:
  - unit: dep_example
    type: attack
    target: objective_id
    start_turn: 1
    route: [approach_waypoint, objective_id]
```

Use real campaign IDs in the result. Every order requires `unit`, `type`, `target`, and `start_turn`; only `route` is optional. Types: `attack`, `counterattack`, `move_to`, `defend`, `hold`, `reserve`, `support`, `air_support`. Targets are declared flag or waypoint IDs, never labels, production points, or free text. Routes contain 1–11 distinct targets and end at `target`; multi-point routes require `attack`, `counterattack`, or `move_to`. Static missions use one target. Choose integer `start_turn` values from 1 through campaign duration; use 1 unless a supported operational reason warrants delay. Do not add prose fields to orders.

## Validate and report

- Parse YAML with duplicate-key rejection. Check exact deployment coverage, known targets, mission/route rules, in-campaign starts, waypoint uniqueness/bounds, and compatibility with existing policy. Recheck both sides as operational plans, including rear security and support protection.
- Run the repository authoring validator with an available interpreter that has project dependencies, from the repository root, without writing compiled artifacts:

  ```python
  from warno_ag.authoring import compile_campaign
  compiled, report = compile_campaign(campaign_directory, campaign_directory / "profile.yaml")
  ```

- The compiler checks the whole campaign and may require a prepared local game catalog. If unavailable or blocked by unrelated source errors, report the precise limitation and the source-level checks completed. Do not repair unrelated files, run game preparation, install, or launch the game as part of this skill.
- Compare against the pre-edit state, including pre-existing uncommitted edits. Confirm changes are confined to `ai.yaml` and necessary `map.yaml.waypoints` edits; preserve unrelated content and formatting where practical.
- Report the files written, each side's concept, and a compact deployment-ID → mission/target/start/route/reason table covering every pawn. Explain new waypoints and agreed assumptions. Distinguish source validation from observed gameplay; native pathfinding, influence, and force assessment still govern execution.
