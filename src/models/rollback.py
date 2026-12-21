import json
from datetime import date, date as Date, datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field, model_validator
from typing_extensions import Annotated

from src.models.discord import DiscordID

# Bump when the shape or meaning of computed data changes, so stored Rollbacks are recomputed
ROLLBACK_VERSION = 3

RollbackStatus = Literal["queued", "computing", "ready", "failed"]
ViewEvent = Literal["opened", "completed", "shared"]
TitleKey = Literal[
    "deepslate_warden", "thornwright", "lantern_bearer", "cartographer", "ember_walker",
    "voidtouched", "questsworn", "hearthkeeper", "bladesong", "respawner", "fresh_spawn",
]
DyeColor = Literal[
    "white", "orange", "magenta", "light_blue", "yellow", "lime", "pink", "gray",
    "light_gray", "cyan", "purple", "blue", "brown", "green", "red", "black",
]
BannerSlot = Literal["field", "bend", "chief", "bordure", "accent", "charge"]

Year = Annotated[int, Field(description="The year this Rollback covers", examples=[2026])]
ThornyID = Annotated[int, Field(description="The ThornyID of the player", examples=[1])]
DataUntil = Annotated[date, Field(description="The last UTC day (inclusive) of data in this Rollback",
                                  examples=["2026-12-26"])]
Percentile = Annotated[float, Field(description="Share of the server's players with a strictly lower value, 0-1",
                                    examples=[0.96])]


# ---------- Shared pieces ----------

class ReferenceCount(BaseModel):
    reference: str = Field(description="The block or item ID", examples=["minecraft:diamond_ore"])
    count: int


class TitleOut(BaseModel):
    key: TitleKey
    name: str = Field(examples=["Deepslate Warden"])
    reason: str = Field(examples=["Mined 42,118 blocks, more than 96% of Everthorn"])
    metric: str = Field(description="The metric this title was won on", examples=["blocks_mined"])
    value: float | int = Field(description="The player's value for the metric. Shares are 0-1", examples=[42118])
    percentile: Percentile
    rarity: int = Field(description="How many players on the server won this same title", examples=[4])
    players: int = Field(description="How many players the server baseline has", examples=[61])


class BannerLayerOut(BaseModel):
    slot: BannerSlot
    pattern: str = Field(description="Bedrock banner pattern texture name without the `banner_` prefix",
                         examples=["gradient_up"])
    color: DyeColor
    reason: str


class BannerOut(BaseModel):
    base: DyeColor
    name: Optional[str] = Field(description="The design's name, e.g. Moonrise", default=None)
    layers: list[BannerLayerOut]


class RollbackStatusOut(BaseModel):
    status: RollbackStatus
    position: int = Field(description="Place in the compute queue, from 1. 0 when computing or done", examples=[0])
    progress: float = Field(description="Rough progress of the computation, 0-1", examples=[0.5])
    error: Optional[str] = Field(description="Why the last computation failed", default=None)


class ViewIn(BaseModel):
    event: ViewEvent


class RollbackViewDB(BaseModel):
    thorny_id: int
    year: int
    opened_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    shared_at: Optional[datetime] = None


class RollbackViewOut(BaseModel):
    opened_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    shared_at: Optional[datetime] = None


# ---------- Player data ----------

class FirstActionOut(BaseModel):
    type: Literal["mine", "place", "use", "kill"]
    reference: str
    dimension: str
    coordinates: Optional[list[int]] = None


class FirstLoginOut(BaseModel):
    time: Optional[datetime] = None
    first_action: Optional[FirstActionOut] = None


class LongestSessionOut(BaseModel):
    start: datetime
    seconds: int


class PlaytimeOut(BaseModel):
    total_seconds: int
    days_played: int
    days_missed: int
    sessions: int
    daily_seconds: dict[str, int] = Field(description="Seconds played per UTC day, only days with play")
    hourly_seconds_utc: list[int] = Field(description="Seconds played per UTC hour of the day, 24 values")
    night_share: float = Field(description="Share of playtime between 20:00 and 04:00 UTC")
    longest_session: Optional[LongestSessionOut] = None
    average_session_seconds: int
    percentile: Percentile


class DepthBandOut(BaseModel):
    from_y: int
    to_y: int
    count: int


class MiningOut(BaseModel):
    blocks_mined: int
    deepest_y: Optional[int] = None
    percentile: Percentile
    top_blocks: list[ReferenceCount]
    ores: list[ReferenceCount]
    depth_bands: list[DepthBandOut]


class BuildingOut(BaseModel):
    blocks_placed: int
    percentile: Percentile
    palette: list[ReferenceCount]


class MainHandItemOut(BaseModel):
    item: str
    count: int
    share: float


class MainHandOut(BaseModel):
    top: list[MainHandItemOut]


class MobCount(BaseModel):
    mob: str
    count: int


class RarestKillOut(BaseModel):
    mob: str
    players: int = Field(description="How many players on the server killed this mob")


class BestiaryOut(BaseModel):
    kills: int
    percentile: Percentile
    mobs: list[MobCount]
    rarest_kill: Optional[RarestKillOut] = None


class CauseCount(BaseModel):
    cause: str
    count: int
    xuid: Optional[str] = Field(description="Set when the cause is another player, for their head", default=None)


class DayCount(BaseModel):
    date: Date
    count: int


class DeathsOut(BaseModel):
    deaths: int
    percentile: Percentile
    causes: list[CauseCount]
    nemesis: Optional[CauseCount] = None
    worst_day: Optional[DayCount] = None


class DimensionsOut(BaseModel):
    overworld: float
    nether: float
    the_end: float


class ChunkOut(BaseModel):
    x: int
    z: int


class FurthestOut(BaseModel):
    x: int
    z: int
    distance: int


class ChunkCount(BaseModel):
    x: int
    z: int
    count: int


class TerritoryOut(BaseModel):
    chunks: int
    percentile: Percentile
    home_chunk: Optional[ChunkOut] = Field(description="The overworld chunk with the most actions", default=None)
    furthest: Optional[FurthestOut] = Field(description="The overworld block furthest from 0, 0", default=None)
    heatmap: list[ChunkCount] = Field(description="Overworld chunks, top 400 by actions")


class FirstQuestOut(BaseModel):
    quest_id: int
    title: str
    completed_at: datetime


class QuestsOut(BaseModel):
    completed: int = Field(description="Quests completed, not counting daily quests")
    dailies: int = Field(description="Daily quests completed")
    longest_daily_streak: int = Field(description="Most consecutive UTC days with a daily quest completed")
    percentile: Percentile
    first: Optional[FirstQuestOut] = None


class CrewMateOut(BaseModel):
    thorny_id: int
    gamertag: Optional[str] = None
    xuid: Optional[str] = Field(description="For the player's head", default=None)
    overlap_seconds: int


class CrewOut(BaseModel):
    duo: Optional[CrewMateOut] = None
    crew: list[CrewMateOut]


class ProjectsOut(BaseModel):
    joined: int
    created: int
    pins: int
    names: list[str]


class RollbackDataOut(BaseModel):
    first_login: FirstLoginOut
    playtime: PlaytimeOut
    mining: MiningOut
    building: BuildingOut
    main_hand: MainHandOut
    bestiary: BestiaryOut
    deaths: DeathsOut
    dimensions: DimensionsOut
    territory: TerritoryOut
    quests: QuestsOut
    crew: CrewOut
    projects: ProjectsOut


class RollbackPlayerDB(BaseModel):
    thorny_id: int
    year: int
    guild_id: DiscordID
    status: RollbackStatus
    progress: float
    error: Optional[str] = None
    data: Optional[dict] = None
    title: Optional[dict] = None
    banner: Optional[dict] = None
    hidden: list[str] = []
    data_until: Optional[date] = None
    computed_at: Optional[datetime] = None
    version: int
    attempts: int = 0

    @model_validator(mode='before')
    @classmethod
    def pre_process_json(cls, data):
        for key in ("data", "title", "banner"):
            if isinstance(data.get(key), str):
                data[key] = json.loads(data[key])

        return data


class RollbackPlayerOut(BaseModel):
    year: Year
    thorny_id: ThornyID
    gamertag: Optional[str] = None
    whitelist: Optional[str] = None
    data_until: DataUntil
    computed_at: datetime
    version: int
    view: RollbackViewOut
    title: TitleOut
    banner: BannerOut
    hidden: list[str] = Field(description="Slide keys with too little data to show", examples=[["dimensions"]])
    data: RollbackDataOut


# ---------- Server ----------

class PlayerMetrics(BaseModel):
    """
    The numbers a player's title and percentiles are ranked on. Every player in a
    guild's baseline has one, and so does the player whose Rollback is computed.
    """
    thorny_id: int
    playtime: int = 0
    night_seconds: int = 0
    blocks_mined: int = 0
    blocks_placed: int = 0
    chunks: int = 0
    nether_actions: int = 0
    end_actions: int = 0
    total_actions: int = 0
    quests_completed: int = 0
    kills: int = 0
    deaths: int = 0

    def has_data(self) -> bool:
        return self.playtime > 0 or self.total_actions > 0 or self.quests_completed > 0 \
            or self.kills > 0 or self.deaths > 0

    @property
    def night_share(self) -> float:
        return self.night_seconds / self.playtime if self.playtime else 0.0

    @property
    def nether_share(self) -> float:
        return self.nether_actions / self.total_actions if self.total_actions else 0.0

    @property
    def end_share(self) -> float:
        return self.end_actions / self.total_actions if self.total_actions else 0.0


class ServerTotals(BaseModel):
    playtime_seconds: int = 0
    blocks_mined: int = 0
    blocks_placed: int = 0
    kills: int = 0
    deaths: int = 0
    quests_completed: int = Field(description="Quests completed, not counting daily quests", default=0)
    projects_created: int = 0


class BusiestDayOut(BaseModel):
    date: Date
    players: int


class ServerYearData(BaseModel):
    """What is stored in `rollback.server_year.data`"""
    players: list[PlayerMetrics]
    titles: dict[str, int] = Field(description="How many baseline players won each title")
    mob_killers: dict[str, int] = Field(description="How many different players killed each mob", default={})
    totals: ServerTotals
    busiest_day: Optional[BusiestDayOut] = None
    top_death_cause: Optional[CauseCount] = None


class RollbackServerDB(BaseModel):
    guild_id: DiscordID
    year: int
    data_until: date
    version: int
    data: ServerYearData
    computed_at: datetime

    @model_validator(mode='before')
    @classmethod
    def pre_process_json(cls, data):
        if isinstance(data.get("data"), str):
            data["data"] = json.loads(data["data"])

        return data


class TitleCount(BaseModel):
    key: TitleKey
    count: int


class HallEntryOut(BaseModel):
    thorny_id: int
    gamertag: Optional[str] = None
    title_key: TitleKey
    banner: BannerOut


class RollbackServerOut(BaseModel):
    year: Year
    data_until: DataUntil
    players: int = Field(description="How many players are in the server baseline", examples=[61])
    totals: ServerTotals
    busiest_day: Optional[BusiestDayOut] = None
    top_death_cause: Optional[CauseCount] = None
    titles: list[TitleCount]
    hall: list[HallEntryOut] = Field(description="Experimental. Players who finished watching their Rollback")
