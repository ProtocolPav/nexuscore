from datetime import datetime, date
from enum import Enum

from pydantic import Field, BaseModel
from typing_extensions import Annotated, Optional

from src.models.discord import DiscordID
from src.models.users.profile import ProfileOut
from src.utils.pagination import CursorQuery

ThornyID = Annotated[int, Field(
    description="The ThornyID of a user. This is a unique number",
    examples=[34]
)]
UserID = Annotated[DiscordID, Field(
    description="The Discord user ID.",
    examples=["123456789012345678"]
)]
GuildID = Annotated[DiscordID, Field(
    description="The Discord guild ID this user is registered in.",
    examples=["123456789012345678"]
)]
JoinDate = Annotated[date, Field(
    description="The date the ThornyID was created. Usually when a user joins the guild",
    examples=['2024-03-03']
)]
Username = Annotated[str, Field(
    description="The discord username this user has. Same format as discord usernames",
    examples=["protocolpav"]
)]
Birthday = Annotated[date, Field(
    description="The user's birthday. This is optional.",
    examples=["2005-03-03"]
)]
Balance = Annotated[int, Field(
    description="The user's balance on the guild.",
    examples=[2]
)]
Active = Annotated[bool, Field(
    description="If the user is in the guild or not.",
    examples=[True]
)]
Role = Annotated[str, Field(
    description="The role of the user",
)]
Patron = Annotated[bool, Field(
    description="Whether the user is a patron or not",
    examples=[True]
)]
Level = Annotated[int, Field(
    description="The user's level",
    examples=[32]
)]
Xp = Annotated[int, Field(
    description="The user's xp",
    examples=[1023]
)]
RequiredXp = Annotated[int, Field(
    description="The xp required to reach the next level",
    examples=[3044]
)]
LastMessage = Annotated[datetime, Field(
    description="The last time the user gained XP",
    examples=['2024-03-03 04:00:00+00:00']
)]
Gamertag = Annotated[str, Field(
    description="The user's gamertag",
    examples=["ProtocolPav"]
)]
Whitelist = Annotated[str, Field(
    description="The gamertag that this user is whitelisted under",
    examples=["ProtocolPav"]
)]
Xuid = Annotated[str, Field(
    description="The user's XUID, determined from Geode",
    examples=['1234567890']
)]
Location = Annotated[tuple[int, int, int], Field(
    description="The last in-game location of the user",
    examples=[(544, 18, -432)]
)]
Dimension = Annotated[str, Field(
    description="The last in-game dimension the user was in",
    examples=['minecraft:overworld']
)]
Hidden = Annotated[bool, Field(
    description="Whether the user should be hidden on the Live Map",
    examples=[True]
)]

class UserDB(BaseModel):
    thorny_id: ThornyID
    user_id: UserID
    guild_id: GuildID
    join_date: JoinDate
    username: Optional[Username]
    birthday: Optional[Birthday]
    balance: Balance
    active: Active
    role: Optional[Role]
    patron: Patron
    level: Level
    xp: Xp
    required_xp: RequiredXp
    last_message: Optional[LastMessage]
    gamertag: Optional[Gamertag]
    whitelist: Optional[Whitelist]
    xuid: Optional[Xuid]
    location: Optional[Location]
    dimension: Optional[Dimension]
    hidden: Hidden

class UserOut(UserDB):
    profile: ProfileOut

class UserIn(BaseModel):
    user_id: UserID
    username: Optional[Username]

class UserUpdate(BaseModel):
    username: Optional[Username] = None
    birthday: Optional[Birthday] = None
    balance: Optional[Balance] = None
    active: Optional[Active] = None
    role: Optional[Role] = None
    patron: Optional[Patron] = None
    level: Optional[Level] = None
    xp: Optional[Xp] = None
    required_xp: Optional[RequiredXp] = None
    last_message: Optional[LastMessage] = None
    gamertag: Optional[Gamertag] = None
    whitelist: Optional[Whitelist] = None
    location: Optional[Location] = None
    dimension: Optional[Dimension] = None
    hidden: Optional[Hidden] = None
    xuid: Optional[Xuid] = None


class UserSortBy(str, Enum):
    thorny_id = "thorny_id"
    username = "username"
    gamertag = "gamertag"
    join_date = "join_date"
    level = "level"
    balance = "balance"
    last_message = "last_message"
    birthday = "birthday"


class SortOrder(str, Enum):
    asc = "asc"
    desc = "desc"


class UserQuery(CursorQuery):
    """Filters, sorting and pagination for listing a guild's users. All filters combine with AND."""
    # Identity
    search: Optional[str] = Field(default=None, description="Case-insensitive partial match on username, gamertag and whitelist", examples=["pav"])
    thorny_ids: Optional[list[int]] = Field(default=None, description="Only these ThornyIDs", examples=[[34, 35]])
    user_ids: Optional[list[DiscordID]] = Field(default=None, description="Only these Discord user IDs", examples=[["123456789012345678"]])
    gamertags: Optional[list[str]] = Field(default=None, description="Exact gamertag match, ignoring case", examples=[["ProtocolPav"]])
    xuids: Optional[list[str]] = Field(default=None, description="Only these XUIDs", examples=[["1234567890"]])

    # Status
    active: Optional[bool] = Field(default=True, description="In the guild or not. Defaults to true; pass false for users who left", examples=[True])
    patron: Optional[bool] = Field(default=None, description="Patrons only, or non-patrons only", examples=[True])
    roles: Optional[list[str]] = Field(default=None, description="Only these roles", examples=[["Dweller"]])
    whitelisted: Optional[bool] = Field(default=None, description="Has a whitelisted gamertag", examples=[True])
    has_gamertag: Optional[bool] = Field(default=None, description="Has a linked gamertag", examples=[True])
    hidden: Optional[bool] = Field(default=None, description="Hidden on the Live Map", examples=[False])

    # Birthdays
    has_birthday: Optional[bool] = Field(default=None, description="Has a birthday set", examples=[True])
    birthday_month: Optional[int] = Field(default=None, ge=1, le=12, description="Birthday falls in this month (1-12)", examples=[3])
    birthday_upcoming_days: Optional[int] = Field(default=None, ge=0, le=366, description="Birthday falls within the next N days, today included", examples=[14])

    # Dates and activity
    joined_after: Optional[date] = Field(default=None, description="Joined on or after this date", examples=["2024-01-01"])
    joined_before: Optional[date] = Field(default=None, description="Joined on or before this date", examples=["2024-12-31"])
    last_message_after: Optional[datetime] = Field(default=None, description="Last gained XP at or after this time", examples=["2024-03-03T04:00:00+00:00"])
    last_message_before: Optional[datetime] = Field(default=None, description="Last gained XP at or before this time", examples=["2024-03-03T04:00:00+00:00"])

    # Stats
    level_min: Optional[int] = Field(default=None, description="Level at least", examples=[10])
    level_max: Optional[int] = Field(default=None, description="Level at most", examples=[50])
    balance_min: Optional[int] = Field(default=None, description="Balance at least", examples=[0])
    balance_max: Optional[int] = Field(default=None, description="Balance at most", examples=[1000])

    # In-game
    dimensions: Optional[list[str]] = Field(default=None, description="Last known dimension", examples=[["minecraft:overworld"]])

    # Sorting
    sort_by: UserSortBy = Field(
        default=UserSortBy.thorny_id,
        description="What to sort by. `birthday` sorts by the next upcoming birthday, not birth year",
        examples=["thorny_id"],
    )
    sort_order: SortOrder = Field(default=SortOrder.asc, description="Sort direction. Empty values always come last", examples=["asc"])
