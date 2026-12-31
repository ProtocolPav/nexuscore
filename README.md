Environment Variables:
- DATABASE_NAME = the name of the database
- DATABASE_USER = user of the database
- DATABASE_PASSWORD = password
- DATABASE_HOST = host IP/url address
- DATABASE_PORT = port
- WEBHOOK_URL = url for the webhook, used for /relay endpoint

## Development database

`uv run reset-db` deletes the database `nexuscore_dev` and creates it again, with all migrations and a made-up server to test with. Run it whenever something breaks or you switch branches. It takes a few seconds.

1. Copy `tests.env.example` to `tests.env` and fill in the password of your local Postgres.
2. Run `uv run reset-db`.
3. Set `DATABASE_NAME` to `nexuscore_dev` where you run Nexuscore. In a `docker-compose.yml`, `DATABASE_NAME: ${DATABASE_NAME:-nexuscore_dev}` lets you choose another one with `DATABASE_NAME=nexuscore_dev_events docker compose up`.

To work on two features at once, give one its own database with `uv run reset-db events`, which creates `nexuscore_dev_events`. Add `--delete` to only delete it.

The command refuses every database with another name, and every database that isn't on your computer.

Migrate a database without resetting it with `alembic upgrade heads`. Use `heads` and not `head`, because two features that were merged separately can each end in their own migration.

### What is always the same
- **Your user:** ProtocolPav, ThornyID `7777`
- **Guild:** `1213827104945471538`
- **Second guild:** `100000000000000001`, to check that guilds can't see each other's data

### What is in it
Dates count back from the day of the reset, so there is always something going on.

- **Players:** 40 in the main guild and 5 in the second one, from regulars to people who left or never joined
- **Activity:** a year of sessions, and about 200,000 kills, blocks and deaths
- **Console commands:** 15 commands from the website's server console, with every status
- **Quests:** 30 finished, running and upcoming ones, 10 daily templates and two months of daily quests, with everyone's progress. Nexuscore creates today's daily quest when it starts
- **Wiki:** 25 pages with their edit history, and one for each project. They are Markdown files in `tools/dev_tools/fixtures/wiki_pages/`
- **Projects and pins:** 12 projects in every status, and 20 pins in all three dimensions

### Keys
These only work on databases made with `uv run reset-db`. They are public, so never add them to a database that others can reach.

| App | Client ID | Client secret | Guild |
|---|---|---|---|
| Thorny | `10000000-0000-4000-8000-000000000001` | `dev-only-thorny` | Any |
| Everthorn Site | `10000000-0000-4000-8000-000000000002` | `dev-only-everthorn-site` | `1213827104945471538` |
| Geode | `10000000-0000-4000-8000-000000000003` | `dev-only-geode` | `1213827104945471538` |
| Amethyst | `10000000-0000-4000-8000-000000000004` | `dev-only-amethyst` | `1213827104945471538` |
| Other Guild | `10000000-0000-4000-8000-000000000005` | `dev-only-other-guild` | `100000000000000001` |
| Master Client | `6b7b4385-85e5-46e2-a03f-45af82fb7286` | `67VCz1WggVBZ6vatkZNhKmg7iKTtmlLSv0oZyd1o5DUHSUPQG2vxQsOFcROfh4LV` | Any |
| Dev Server Key | `ffcafb02-3af2-40e2-8e62-93b6a49ee415` | `Qe79W9buJYRGdWMuXBkRbk_9coAlcN4AvGCiXoc5z4ior0sxxhb5NI5SD12tQB1T` | `1213827104945471538` |

Everthorn Site only uses the `server.console` scopes on its server, never in a page.

Each app's key only has the scopes that the app uses. If an app starts calling a new kind of route, add the scope in `tools/dev_tools/fixtures/clients.py`, and to its key in production. The last two keys have every scope their type can have.
