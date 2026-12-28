# CADRAN bot

Plain Python on GitHub Actions. No paid service.

## How the pipeline works

**Bot → Notion → Muse → @daily.vintage.watch**

1. Every day at 10:17 (Abidjan time) the bot reads the brands' catalogues and 15 watch news sites, picks a watch, draws the 4 CADRAN slides (1080x1350) and writes the French caption with the FCFA price and « Vu d'Abidjan ».
2. It adds one row to the Notion database **CADRAN — à publier**: Titre, Slides (1 to 4), Caption, Source, Statut = `Prêt`.
3. Muse publishes the rows marked `Prêt`, sets `Publié` and fills in "Lien du post". The bot never does.

When there is nothing worth posting, Notion is not touched. A row with the same Titre or the same Source is never created twice.

If Notion fails, the run turns red, an issue is opened, and the carousel stays in `posts/`. The next run sends it again.

## Secrets

*Settings > Secrets and variables > Actions > New repository secret*

| Name | Value |
|---|---|
| `NOTION_TOKEN` | The secret of the Notion integration (notion.so/my-integrations) |
| `NOTION_DATABASE_ID` | `444e357ed3d9812e9a67edb428906b91` |

The database must be shared with the integration: open it in Notion, `•••` > *Connections* > add the integration. Otherwise Notion answers 404.

Notion API version: `2026-03-11`.

## Test with one manual run

Rows are created as `Prêt`, so pause Muse first if you want to look before it publishes.

*Actions > 1 - Préparer le post du jour > Run workflow.* Success: a green run, the line "Sent to Notion: ..." in the step "Envoyer dans Notion", and one new row with 4 slides.

## Rules a carousel must pass

- Photos come from the brand's own site, 1500 pixels or more on the long side, sharp, square or upright. The size is measured on the file. Otherwise: no carousel, no row.
- The price must match between the brand's catalogue and its product page. It is shown with its approximate value in FCFA (1 EUR = 655.957 FCFA; other currencies through the European Central Bank's daily rates).
- A specification that contradicts itself on the page is removed. At least 3 must remain.
- Exactly 4 slides, 5 to 8 hashtags, a source, and the West African angle.

## Write about a news story yourself

Each day an issue "Veille du ..." lists what the watch sites talk about. **Écrire ce post** opens a form: one comment per slide, the official price, the brand's page. Send it, then add the label `ecrire`. The carousel goes to Notion like the others.

## Change things

- **Brands and news sites:** `config.json`.
- **Tone:** your sentences in `ma-voix.json`, the built-in ones in `cadran/texts.py`. If you correct a comment in Notion before Muse publishes it, the bot remembers.
- **Only new watches:** set `"combler_avec_catalogue": false`. Otherwise quiet days show a watch already on sale, labelled **À DÉCOUVRIR**.
- **A ready-made post:** put a file like `manuels/exemples/silberstein.json` in `manuels/`. It needs 4 slides and is sent at the next run.

## Free AI trial

*Actions > 3 - Essayer l'IA gratuite.* A free model drafts posts from the news into an issue. Nothing goes to Notion. Not run yet: judge the drafts first.

## Limits

It covers brands with an open catalogue. Photos belong to the brands: they are credited, but ask for press permission.

## Tests

`pip install -r requirements.txt pytest pyyaml && python -m pytest`
