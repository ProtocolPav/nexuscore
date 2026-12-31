---
name: database-change
description: Change the Nexuscore database. Use this whenever you add or change a table, column, index or constraint, write or fix an Alembic migration, get "Multiple head revisions" or "Can't locate revision", or need to update the test data in the development database.
---

# Changing the database

## 1. Use a database of your own

Give the branch its own database, so other branches can't break it:

```bash
uv run reset-db <feature>    # creates nexuscore_dev_<feature>
```

This needs `tests.env`. In a new worktree, copy it from another checkout or from `tests.env.example`.

Never use or change a database that isn't called `nexuscore_dev`, `nexuscore_dev_<feature>` or `<name>_test`. The others can hold data that can't be replaced.

## 2. Write the migration

```bash
uv run alembic revision --head heads -m "<short-description>"
```

This needs no database or environment variables. `--head heads` also joins branches that were merged separately, so `down_revision` can be several revisions.

- Write raw SQL with `op.execute()`. The latest files in `src/migrations/versions/` show the style.
- Existing rows must survive: give a new `NOT NULL` column a default or fill it in the migration.
- **Never change `down_revision` in a migration that has already run somewhere.** Alembic then thinks the new parent ran too, and skips it without an error.
- Never edit a migration that is already in develop. Write a new one.

## 3. Update the models

Update the models in `src/models/` and the queries in `src/repositories/`. `AGENTS.md` describes the layers.

## 4. Update the test data

The fixtures are in `tools/dev_tools/fixtures/`. A new table gets its own file with a `load` function, called from `load` in `__init__.py`, after the tables it refers to.

- Data is made up. The repository is public, so nothing may come from real members.
- Every reset gives the same data: use `random.Random("<fixed text>")`, and count dates back from `now`.
- Include the unusual cases too, such as empty optional fields, the longest allowed text and things that ended.
- Pavel's user, the guild ids and the keys in `clients.py` stay the same.
- After inserting ids yourself, move the table's sequence past them, as in `players.py`.

## 5. Check it

```bash
uv run reset-db <feature>
uv run test
```

The first runs every migration on an empty database and loads the fixtures. `tests/dev_tools/test_fixtures.py` does the same on every pull request.

When the branch is merged, delete its database with `uv run reset-db <feature> --delete`.

## When Alembic complains

| Message | Do this |
|---|---|
| `Multiple head revisions are present` | Run `uv run alembic upgrade heads`, not `head` |
| `Multiple heads are present` | Add `--head heads` to `alembic revision` |
| `Can't locate revision identified by ...` | Another branch migrated this database. Run `uv run reset-db`, or give the branch its own |
