# How quests should work

The tests in this folder check these rules. Pavel agreed on them on 27 December 2026.

- A rule without a note works and has a test. "Bug" means that it doesn't work yet: its test is marked in `tests/helpers/known_bugs.py`.
- Ask Pavel before you change a rule or add one. Change the rule, its test and the code in the same pull request.
- Remove the note when the bug is fixed. Numbers stay the same, so a new rule gets the next free one.

## Unusual situations

| # | Rule | Note |
|---|---|---|
| 1 | More kills than an objective needs are saved as what it needs, without an error | Bug [215](https://github.com/ProtocolPav/nexuscore/issues/215) |
| 2 | The game can't lower a count. An admin can, because the site marks the change as a correction | Bug [215](https://github.com/ProtocolPav/nexuscore/issues/215), [site 270](https://github.com/ProtocolPav/everthorn-site/issues/270) |
| 3 | An objective can't be completed before its number is reached | Bug [215](https://github.com/ProtocolPav/nexuscore/issues/215) |
| 4 | Only one objective of a quest is active at a time | Bug [215](https://github.com/ProtocolPav/nexuscore/issues/215) |
| 5 | A player can still finish just after the quest ends, until the background loop runs (every minute) | |
| 6 | Extending an ended quest doesn't bring anyone back. Thorny doesn't offer it again to players who were on it | |
| 7 | When an admin rolls today's daily again, players who finished it can do the new one too | |
| 8 | An admin can remove an objective or reward. Players on that objective move on to the next one | Planned in [197](https://github.com/ProtocolPav/nexuscore/issues/197), no test yet |
| 9 | A new quest can't be over already. An edit can put the end in the past, to end a quest early | Bug [214](https://github.com/ProtocolPav/nexuscore/issues/214) |
| 10 | A title has at most 80 characters | Bug [214](https://github.com/ProtocolPav/nexuscore/issues/214) |
| 11 | A timer is at least 1 second, and at least 1 death is allowed | Bug [214](https://github.com/ProtocolPav/nexuscore/issues/214) |
| 12 | Players stay on a quest when its start is moved to the future | |

## Creating a quest

| # | Rule | Note |
|---|---|---|
| 13 | A quest is minor, side, story or weekly. Dailies can't be made by hand | |
| 14 | An objective is kill, mine, script event or visit, and all its targets are that type | |
| 15 | An objective has at least one target, and every target needs at least 1 | |
| 16 | A reward is either nugs or an item with a count, never both and never neither | |
| 17 | Objectives come back in their order, whatever order they were sent in | |
| 18 | A quest that ends before it starts is refused | Bug [214](https://github.com/ProtocolPav/nexuscore/issues/214) |
| 19 | A quest without objectives, or with two in the same position, is refused | Bug [214](https://github.com/ProtocolPav/nexuscore/issues/214) |
| 20 | An empty title, or one of only spaces, is refused | Bug [214](https://github.com/ProtocolPav/nexuscore/issues/214) |
| 21 | "Any of these" needs a total of at least 1 | Bug [214](https://github.com/ProtocolPav/nexuscore/issues/214) |
| 22 | Negative nugs and 0 items are refused | Bug [214](https://github.com/ProtocolPav/nexuscore/issues/214) |
| 23 | The creator must be a player in the same guild | Bug [205](https://github.com/ProtocolPav/nexuscore/issues/205) |
| 24 | A guild only sees and edits its own quests | |
| 25 | The list shows the newest quest first, and can be filtered by running, future, past, type, dates and creator | |

## Editing a quest

| # | Rule | Note |
|---|---|---|
| 26 | An edit only changes what is sent | |
| 27 | A quest can be edited while players are on it, targets included | |
| 28 | An edit follows the same rules as a new quest (13 to 23) | Partly bug [214](https://github.com/ProtocolPav/nexuscore/issues/214) |
| 29 | If one part of an edit is wrong, nothing is saved | |
| 30 | A changed target keeps its count: 4 witches become 4 zombies | |
| 31 | Changing how many are needed keeps the count | |
| 32 | A new target starts at 0, and a removed one disappears | Bug [216](https://github.com/ProtocolPav/nexuscore/issues/216) |
| 33 | A new objective is added for everyone still on the quest | Bug [216](https://github.com/ProtocolPav/nexuscore/issues/216) |
| 34 | A new limit on deaths starts counting at 0 | Bug [216](https://github.com/ProtocolPav/nexuscore/issues/216) |
| 35 | Every edited quest can still be finished by the players on it | Bug [216](https://github.com/ProtocolPav/nexuscore/issues/216) |
| 36 | Finished, failed and dropped attempts stay as they were | |
| 37 | Someone who accepts later gets the edited quest | |
| 38 | An objective's custom text can be emptied, and a nugs reward can become an item | Bug [221](https://github.com/ProtocolPav/nexuscore/issues/221) |

## Accepting and playing

| # | Rule | Note |
|---|---|---|
| 39 | A quest can only be accepted while it runs | |
| 40 | An accepted quest waits: it starts when the player starts its first objective in game | |
| 41 | A player can be on several quests at once. The one accepted first is the active one, then the next | |
| 42 | A player can do the same quest again, also after completing it, and even twice at once | Thorny limits this, not the API |
| 43 | Quests and players never affect each other's progress | |
| 44 | A save only changes what is sent | |
| 45 | Deaths are only counted when the objective has a limit | |
| 46 | A completed quest can have failed objectives: the game skips one that way when its timer or deaths run out | |
| 47 | A completed quest can't have objectives that are still open | Bug [215](https://github.com/ProtocolPav/nexuscore/issues/215) |
| 48 | Negative counts, and targets that aren't in the objective, are refused | Bug [215](https://github.com/ProtocolPav/nexuscore/issues/215) |
| 49 | Once a quest is completed, failed or dropped, nothing about that attempt changes | |
| 50 | Dropping only drops the active quest. The objective they were on is dropped, and later ones stay pending | |
| 51 | When a quest ends, everyone still on it is marked abandoned, also if they never started | |
| 52 | A guild can't see or change another guild's progress | Bug [145](https://github.com/ProtocolPav/nexuscore/issues/145) |

## Daily quests

| # | Rule | Note |
|---|---|---|
| 53 | Each guild has one daily per day, made from its own enabled templates. Without templates there is none | |
| 54 | A daily starts at midnight UTC and runs 30 hours, so it overlaps the next one by 6 | |
| 55 | The same template isn't used two days in a row, unless it is the only one | |
| 56 | A template with a higher weight is chosen more often | |
| 57 | Dailies are made 7 days ahead, today included, and an edited one is kept | |
| 58 | A daily's dates and type can't be edited, the rest can | |
| 59 | Deleting a template keeps the dailies it already made | |
| 60 | A daily can be done once. Someone who failed or dropped it can't try again | |
| 61 | Accepting it again gives the same progress back, also at the same moment | At the same moment: bug [217](https://github.com/ProtocolPav/nexuscore/issues/217) |
| 62 | A player still on yesterday's daily finishes that first. Once it is finished or ends, they get today's | |
| 63 | A new player gets today's daily, not yesterday's | |
| 64 | A daily and a normal quest can be done at the same time | |
| 65 | Rolling a daily again uses another template, and abandons the old one for players still on it | |
| 66 | A replaced daily for a coming day isn't listed anymore | Bug [219](https://github.com/ProtocolPav/nexuscore/issues/219) |
| 67 | A template that can be saved can always make a quest, and one guild's problem doesn't stop the others | Bug [218](https://github.com/ProtocolPav/nexuscore/issues/218) |

## Statistics

| # | Rule | Note |
|---|---|---|
| 68 | Every attempt counts in the totals, but each player counts once in the number of players | |
| 69 | Completion time runs from the start of the first objective to the end of the quest | |
| 70 | An objective only counts for players who started it | Bug [220](https://github.com/ProtocolPav/nexuscore/issues/220) |
| 71 | Activity per day goes by when the quest was accepted | |
| 72 | A reward counts as given once its objective is completed | |
