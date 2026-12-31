from datetime import datetime
from typing import Annotated, Literal, Optional

from pydantic import AfterValidator, AwareDatetime, BaseModel, BeforeValidator, Field

from src.utils.pagination import CursorQuery

# The highest number that fits in the database
_MAX_ID = 2 ** 63 - 1


def _storable(text: str) -> str:
    if "\x00" in text:
        raise ValueError("Postgres can't store a null character")
    return text


def _not_blank(text: str) -> str:
    if not text.strip():
        raise ValueError("The text is empty")
    return text


CommandID = Annotated[int, Field(
    description="The ID of the log entry",
    examples=[512]
)]
GuildID = Annotated[int, Field(
    description="The Discord guild ID whose server the command is for",
    examples=[123456789012345678]
)]
CommandTime = Annotated[datetime, Field(
    description="When the command was submitted",
)]
DiscordID = Annotated[int, Field(
    description="The Discord user ID of whoever submitted the command",
    examples=[123456789012345678],
    ge=1,
    le=_MAX_ID
)]
# JavaScript rounds numbers this large
DiscordIDText = Annotated[str, BeforeValidator(str), Field(
    description="The Discord user ID of whoever submitted the command, as text",
    examples=["123456789012345678"]
)]
ThornyID = Annotated[int, Field(
    description="The ThornyID of whoever submitted the command. Empty if they aren't a user of this guild",
    examples=[34]
)]
CommandText = Annotated[str, Field(
    description="The command, exactly as it was submitted",
    examples=["/say Hello!"]
)]
CommandStatus = Annotated[Literal['pending', 'sent', 'rejected', 'failed', 'unknown'], Field(
    description="- `pending`: saved, and not finished yet\n"
                "- `sent`: the server accepted it. This doesn't mean that it worked in game\n"
                "- `rejected`: they aren't allowed to send commands\n"
                "- `failed`: it wasn't sent\n"
                "- `unknown`: it may have been sent, but the result can't be determined",
    examples=['sent']
)]
CommandResult = Annotated[Literal['sent', 'failed', 'unknown'], Field(
    description="What happened to the command",
    examples=['sent']
)]
CommandError = Annotated[str, Field(
    description="Why it failed, or why the result is unknown",
    examples=["The server isn't running"]
)]


class ConsoleCommandDB(BaseModel):
    id: CommandID
    guild_id: GuildID
    time: CommandTime
    discord_id: DiscordID
    thorny_id: Optional[ThornyID]
    command: CommandText
    status: CommandStatus
    error: Optional[CommandError]


class ConsoleCommandOut(BaseModel):
    id: CommandID
    time: CommandTime
    discord_id: DiscordIDText
    thorny_id: Optional[ThornyID]
    command: CommandText
    status: CommandStatus
    error: Optional[CommandError]


class ConsoleCommandIn(BaseModel):
    discord_id: DiscordID
    command: Annotated[CommandText, Field(max_length=10_000), AfterValidator(_storable), AfterValidator(_not_blank)]


class ConsoleCommandResultIn(BaseModel):
    status: CommandResult
    error: Optional[Annotated[CommandError, Field(max_length=1_000), AfterValidator(_storable)]] = None


class ConsoleCommandQuery(CursorQuery):
    """Filters and pagination for the console command log. All filters combine with AND."""
    thorny_ids: Optional[list[Annotated[int, Field(ge=1, le=_MAX_ID)]]] = Field(
        default=None, description="Only commands submitted by these users", examples=[[34, 35]])
    search: Optional[Annotated[str, AfterValidator(_storable)]] = Field(
        default=None, description="Only commands that contain this text, ignoring case", examples=["gamemode"])
    after: Optional[AwareDatetime] = Field(
        default=None, description="Submitted at or after this time", examples=["2026-12-01T00:00:00+00:00"])
    before: Optional[AwareDatetime] = Field(
        default=None, description="Submitted at or before this time", examples=["2026-12-31T23:59:59+00:00"])
