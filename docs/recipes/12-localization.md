# 12. Campaign text

[Recipe index](../RECIPES.md)

Write the English text in each campaign field. For example, change an event body like this.

```yaml
text:
  en: Reserves will arrive this evening.
```

The build writes English to WARNO's US and DEV dictionaries. It writes `NA` to the RU, FR, GER, SPA, POL, and SC banks. The compiler keeps numbered placeholders such as `%1` and country markup such as `#US` where the game uses them. Empty entries the game expects to be blank stay blank.

Existing `ru:` values and non-English tables in `localization.yaml` can stay in the source. The build handles the placeholder text automatically. You can omit `localization.yaml`. If you keep an optional `translations.en` override, its keys match the exact English source text.

## Rename a battalion, company, or platoon

Edit the base `name` and any existing `name_text.en` override. Use `organization_text.en` for the regiment and `formation.division_text.en` for the shared division heading. Keep these names within 30 UTF-16 units, including spaces and punctuation. [Roster guide](03-rosters.md)

Run a source check before building.

```powershell
./.venv/Scripts/python.exe -B scripts/campaign.py check campaigns/my-campaign --game $game --output artifacts/localization-check-01
```
