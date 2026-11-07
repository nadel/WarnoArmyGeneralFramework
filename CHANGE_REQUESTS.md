# GM-specified feature requests for things to add in the future. Agents should only take on the specific task (+children of the tasks) given to them.
## building campaigns seems to always overwrite existing campaigns
- I assume there must be some identifier that is being reused
- success criteria: build and install 2 campaigns from different folders in `WarnoArmyGeneralFramework/campaigns`, and have them both visible in WARNO at the same time.
#### Inititial attempt:
Your in-game check corrects the diagnosis: the campaigns are installed separately; they are not overwriting each other. The latest one becomes active because [installation replaces the `ActivatedMods` list (line 588)](/mnt/c/DCS-Dev/WarnoArmyGeneralFramework/warno_ag/full_campaign.py:588).

It also reveals a second obstacle to the request’s success criterion. I compared the two existing bundles: both contain different data at the same gameplay paths, including Gen/NDF/GFX/Deck.ndfbin, Division.ndfbin, and Pawn.ndfbin. The builder [copies and modifies a complete candidate for each campaign (line 3651)](/mnt/c/DCS-Dev/WarnoArmyGeneralFramework/warno_ag/bruderkrieg.py:3651). Their distinct campaign IDs prevent an install-directory collision, but do not remove those shared game-data conflicts. That is consistent with WARNO refusing to activate both.

So fixing the activation script alone would still leave two incompatible mods. To show both campaigns at once, the build process would likely need to combine them into one mod with both scenarios and their shared data merged, or produce independently compatible packages through a larger packaging redesign. I made no changes.

## pawn editor: formation ordering
- give me drag/drop or at least an up/down arrow to change the ordering of battalions/companies/platoons/units