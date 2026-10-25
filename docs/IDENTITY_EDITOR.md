# Campaign identity editor

Launch from the repository in PowerShell:

```powershell
./.venv/Scripts/python.exe -B scripts/identity_editor.py campaigns/my-campaign
```

You can also omit the campaign folder and choose one with **Browse**, then **Open**. No game installation or unit catalog is needed.

- **Campaign ID** identifies the generated scenario, GUID, local mod and localization keys. Give every campaign copy a different ID. **Generate unique ID** combines the campaign name with a random suffix. IDs use 1–48 lowercase letters, digits and underscores, starting with a letter. The editor rejects IDs already used by a campaign in a sibling folder; copies stored elsewhere must also use distinct IDs.
- **Participating nation flags** accepts space-separated tokens such as `#US #SOV` or `#FR #RFA`. Their order is preserved. These are display flags; force countries are configured separately.
- **Region** becomes `#medium{REGION}` in the campaign list.
- **Campaign name** is a short title of at most three words. It becomes both the trailing part of `menu.header.en` and `title.en`.
- **Campaign description** is free text for the setting and a few sentences of context. Paragraph breaks are preserved.
- **NATO forces** and **Pact forces** edit `menu.side_forces`. Existing descriptions are loaded; missing descriptions default to `#US Forces` and `#SOV Forces`.

The preview shows the exact header markup written to YAML. The editor leaves summary, subtitle, artwork, attacker, side captions, rosters and gameplay settings as authored. The compiler still uses subtitle in briefing/menu text, so it is retained.

Changing the campaign ID also synchronizes `campaign.template` and `profile.id`, gives the strategic map an independent name in profile/world, and updates private event-image namespaces and profile tokens. The stock source template and artwork paths stay intact. This edits the current source folder; use the existing `scripts/campaign.py clone` command to make a separate source copy first when needed.

**Save** or **Ctrl+S** writes the changes together and creates `backups/backup-NN` with the replaced files. Concurrent edits cause a save error; reopen the source to load them. Changed English strings receive `ru: NA`, and enabled non-English translation tables get `NA` entries with required native tokens preserved. Existing translations for unchanged strings are retained.

Rebuild the campaign after saving and begin a new game to check identity changes. Changing an ID creates a new built mod identity; it does not uninstall an older built mod or migrate saved games.
