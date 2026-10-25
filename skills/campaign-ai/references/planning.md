# Planning believable campaign orders

Use these criteria with the selected campaign's authored facts. They guide military judgment rather than prescribe a fixed force split or doctrine for every scenario.

## Assess forces and objectives

Read the actual roster, strategic type, and support configuration. Resolve opaque pack IDs through local `packs.yaml` or available repository catalog data before drawing conclusions about equipment. Where counts are expressed as pack count and pack size, account for both. A command icon does not prove command vehicles exist; a tank visual does not prove a tank battalion. If missing composition would change the assignment, explain what is unknown and propose a role for the user to approve.

Assess each force using its effective combat mix, mobility, transport, command/support assets, fatigue, casualties, and current/normal AP. Fatigue runs from 0 fresh to 8 exhausted. A maximum-loss percentage is a bound, not an exact remaining-strength value. `frozen_turns: n` locks a deployed formation for its first n owner turns; an order does not remove that lock. Prefer a static useful order at turn 1 for a locked pawn unless a later executable mission is justified. A late mission start provides no earlier scripted defense.

Read the full victory conditions, scoring, and campaign duration, together with the briefing. Separate the decisive objective from useful intermediate ground and rear security. If the text contradicts executable victory rules or either side has no discernible purpose, describe the contradiction and propose an interpretation for approval. Do not import the example Kacha campaign's strategy into other campaigns.

Both sides need a rational plan based on the authored starting situation. Do not use the full enemy roster to invent foreknowledge of hidden decisions or future player moves. Military plausibility takes priority over artificial difficulty, equal force distribution, or a scripted historical outcome the author did not request.

## Assign complementary roles

| Formation/circumstance | Planning consideration |
| --- | --- |
| Capable maneuver force | Concentrate enough strength on the decisive approach; coordinate nearby forces rather than scattering unsupported attacks. |
| Infantry or depleted garrison | Secure important terrain and objectives, cover an exposed flank, or delay on a credible position consistent with remaining capability. |
| Armor/mechanized force | Favor maneuver space and achievable advances; avoid unsupported thrusts through restrictive approaches when alternatives exist. |
| Reconnaissance/light force | Cover approaches or pursue limited, credible objectives; do not treat reconnaissance as expendable assault infantry. |
| Artillery/HQ/supply | Choose a protected useful position supporting the main effort within actual configured capabilities. Do not send a weak support pawn to seize enemy ground. |
| Air defense | Protect vulnerable concentrations, logistics, or decisive positions; consider actual support configuration and deployment behavior. |
| On-board reserve | Use a credible friendly position and preserve combat power. `reserve` expresses a static intention, not an automatic reaction to a breakthrough. |
| Isolated, exhausted, or locked force | Prefer a useful feasible task; do not assume immediate mobility or adequate offensive power. |

These are considerations, not mandatory mappings from names to mission types. Assign `attack`, `counterattack`, or `move_to` for movement intent and `defend`, `hold`, `reserve`, `support`, or `air_support` for static intentions. A static mission at a distant point is not a multi-stage relocation plan. Explain any important movement/holding sequence the allowed schema cannot express and ask about a simpler alternative.

Do not claim `counterattack` waits for an enemy capture, `hold` creates a hard lock, `support` automatically follows another pawn, or `air_support` creates an aircraft tasking system. Mission labels do not implement those conditional behaviors. Check current engine mappings when a distinction matters.

Prefer one clear task per pawn and enough protection for exposed support and decisive rear objectives. An offensive side can retain defenders; a defensive side can have a limited counterstroke. Leave a reserve only if the force and geography justify it; no fixed percentage is required. Do not send all pawns to one point merely because it has the highest score.

## Geography, waypoints, and timing

Use `map.yaml`, `profile.yaml`, and available terrain/world/geodata to establish the native coordinate system, bounds, traversable corridors, barriers, and front. Native `[x, y]` values are not longitude/latitude or raster cells. Consult `docs/recipes/13-geography.md` if conversion is needed; add no synthetic coordinates based on guessed axis direction.

Reuse existing flags/waypoints along a credible approach. Add a waypoint when it serves a concrete purpose such as avoiding a barrier, covering a flank, or putting support near its protected area without dragging it onto a victory flag. Place it inside profile bounds on plausibly reachable terrain. Waypoints are invisible position targets, not new objectives or road/path definitions. They cannot make a blocked path legal or establish supply by themselves.

Routes should advance toward their assigned objective without needless reversals or zigzags, remain within the 11-target limit, and avoid exposing support behind an unsecured thrust. Check relative separation against available support configuration, without inventing a universal support radius. Existing map waypoints may also be used by phases or arrivals; do not repurpose them without checking all references.

Check `refresh_each_turn`, `continuous_route`, `retain_route_progress`, and transit/radius policy before depending on route behavior. Intermediate targets can be selected through influence ownership, and waypoint arrival tolerance can affect progression. A geometric line alone does not establish that a route will execute as intended.

Use mobility and geographic scale to assess whether objectives are feasible before the deadline; do not translate native distance directly into turns without verified movement rules. Prefer a turn-1 start for already deployed pawns. Delay an initial mission only for a specific supported reason. Do not describe delayed starts as exact synchronization, conditional activation, or guaranteed arrival times.

## Resolve uncertainties before committing a plan

Present the missing/conflicting fact, why it changes orders, your proposed assumption, and the exact resulting action. For example:

> The briefing calls the bridge the decisive objective, but victory requires the rail junction. I propose treating the junction as the main effort and the bridge as an approach objective, routing the maneuver battalions through it. Please agree or give an alternative.

For conflicting active policy, identify the precise field and affected formations. For example, a native-controlled side without the necessary scripted exceptions will not execute those private missions, while active phase orders can replace the new initial plan later. Offer a concrete plan within the existing controls or identify the specific separate policy change needed. Wait for a decision; the skill's normal write scope remains `ai.yaml` and map waypoints.

If reinforcements, production groups, or event spawns exist, explicitly refuse the unsupported campaign rather than offering an assumption that removes them. Name the source entries and explain that the campaign author must separately arrange starting deployments. Turn-1 aviation wings retain their existing aviation behavior and receive no fabricated deployment IDs; later or conditional wing availability must be called out as unsupported.
