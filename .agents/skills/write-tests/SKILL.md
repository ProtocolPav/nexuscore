---
name: write-tests
description: Write or review tests for Nexuscore. Use this whenever you add or change a route, service, query or model, fix a bug, review a pull request that changes behaviour, or when the coverage check on GitHub fails.
---

# Writing tests

## 1. Know what should happen

The tests are the rules: they say how Nexuscore works, and their names can be read as a list. Look there first. A test that exists counts as agreed, so ask Pavel before you change what it expects.

They only describe the API. Thorny, Amethyst and the site can have limits of their own on top of it, such as Thorny hiding quests that a player already did. Those don't belong here.

When no test, issue or person says what should happen, **ask Pavel**. Don't guess, and don't copy what the code does now, because that may be the bug. Ask with an example and a suggestion: "A player has 3 of 10 kills and the game says the objective is completed. I'd refuse that. Okay?"

The answer becomes a test.

## 2. Choose the place

| What | Where |
|---|---|
| A calculation that doesn't need the database | `tests/unit/` |
| Everything else, as a request to the API | `tests/routes/`, in the file of its topic |
| `reset-db` and the test data | `tests/dev_tools/` |

Don't replace the database or a repository with a fake one. Most bugs so far were in the SQL.

## 3. Go through the cases

For every route you add or change, go through this list and test each line that applies. Say in the pull request which ones you left out on purpose.

**It works**
- The answer has the right data, and reading it again gives the same
- An edit only changes what was sent
- A list has the right order, every filter works, and it can be empty

**It refuses**
- Missing fields, wrong types, `null`, empty text and text of only spaces
- 0, negative numbers, the highest number that is allowed and one more, and numbers that don't fit in the database column
- Dates in the wrong order, in the past, and exactly on the limit
- An id that doesn't exist
- Something that can't be done anymore, such as changing a finished quest
- After a refusal, nothing was saved, also when only one part was wrong

**Who may do it**
- Another guild's data can't be seen, changed or referred to. Use the `other_guild` fixture
- A token without the right scope is refused. `tests/unit/test_route_tokens.py` already checks that every route needs a token

**The moments in between**
- The same request twice, and several at the same moment with `guild.api.at_once(...)`
- Things that aren't finished, such as a player who is still online or on a quest
- What happens to people who are using something while it is edited or deleted
- The change of a day, month or year

A wrong request is never answered with a 500.

## 4. Write them

- One test checks one thing. Its name is a sentence that says what should happen: `test_a_finished_quest_cant_be_changed`.
- Use the `guild` fixture, and `ok(...)` and `refused(...)` from `tests/helpers/api.py`. The other helpers make quests, dailies, projects and activity.
- Check values, not only the status code.
- Use `pytest.mark.parametrize` for the same check with other values.
- Prepare things through the API, the way the apps do it. Only use `guild.api.sql(...)` for what the API can't do, such as activity in the past.
- See every new test fail once. Break the code it checks, run it, and put the code back.

## 5. Bugs

Fixing one: write the test first and see it fail, then fix it.

Found one that you aren't fixing now: open an issue, add a mark to `tests/helpers/known_bugs.py` and put it on the test. When it is fixed, remove the mark.

Never change a test only to make it pass. If Pavel agrees that it is wrong, say why in the commit.

## 6. Check it

```bash
uv run test
uv run test --cov --cov-report=term-missing:skip-covered
```

The second shows which lines no test runs. GitHub fails a pull request when less than 90% is covered. Never lower that number or leave files out to get past it.

Coverage only says that a line ran, not that the result was right. The list in step 3 matters more.
