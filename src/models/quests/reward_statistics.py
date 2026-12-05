from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field

from src.utils.minecraft_id import MINECRAFT_REGEX_PATTERN


class RewardStatisticsQuery(BaseModel):
    window_days: int = Field(
        description="Length of the recent window in days. `recent_*` fields count rewards given in "
                    "the last `window_days` days",
        examples=[30],
        default=30,
        ge=1,
        le=365,
    )
    baseline_windows: int = Field(
        description="How many windows before the recent one are averaged into `baseline_amount`. "
                    "0 turns the baseline off",
        examples=[3],
        default=3,
        ge=0,
        le=12,
    )
    weeks: int = Field(
        description="Number of rolling 7-day buckets to return in `weekly`, oldest first. 0 returns none",
        examples=[12],
        default=12,
        ge=0,
        le=52,
    )
    items: Optional[list[str]] = Field(
        description="Only return these items. When set, the balance (Nugs) entry is left out",
        examples=[["minecraft:diamond"]],
        default=None,
    )
    quest_types: Optional[list[str]] = Field(
        description="Only count rewards from quests of these types",
        examples=[["side", "daily"]],
        default=None,
    )
    distribution_days: int = Field(
        description="How many days back `balance_distribution` looks at, by quest start time",
        examples=[90],
        default=90,
        ge=1,
        le=730,
    )


class RewardUsageWeek(BaseModel):
    week_start: datetime = Field(description="Start of this rolling 7-day bucket")
    amount: int = Field(description="Total amount given in this bucket", examples=[52])


class RewardUsageOut(BaseModel):
    item: Optional[str] = Field(
        description="The item ID. `null` means the balance (Nugs) reward",
        pattern=MINECRAFT_REGEX_PATTERN,
        examples=["minecraft:diamond"],
    )
    total_amount: int = Field(description="All-time amount given. Item count for items, Nugs for balance",
                              examples=[1284])
    total_grants: int = Field(description="All-time number of times this reward was given", examples=[402])
    recent_amount: int = Field(description="Amount given in the recent window", examples=[186])
    recent_grants: int = Field(description="Times given in the recent window", examples=[61])
    recent_players: int = Field(description="Distinct players who received it in the recent window",
                                examples=[48])
    baseline_amount: Optional[float] = Field(
        description="Average amount given per window over the `baseline_windows` windows before the recent one. "
                    "`null` when the baseline is turned off",
        examples=[71.3],
    )
    last_given_at: Optional[datetime] = Field(description="When this reward was last given")
    weekly: list[RewardUsageWeek] = Field(description="Amount given per rolling 7-day bucket, oldest first")


class QuestTypeBalance(BaseModel):
    quest_type: str = Field(description="The quest type", examples=["side"])
    median_total: float = Field(description="Median total Nugs a quest of this type pays", examples=[5])
    quests: int = Field(description="Number of quests this is based on", examples=[24])


class BalanceDistribution(BaseModel):
    objective_median: Optional[float] = Field(description="Median Nugs reward on an objective", examples=[3])
    objective_p90: Optional[float] = Field(description="90th percentile Nugs reward on an objective",
                                           examples=[6])
    objective_max: Optional[int] = Field(description="Largest Nugs reward on an objective", examples=[12])
    objectives: int = Field(description="Number of objective Nugs rewards this is based on", examples=[80])
    by_quest_type: list[QuestTypeBalance] = Field(description="Median total Nugs per quest, by quest type")


class RewardStatisticsOut(BaseModel):
    generated_at: datetime = Field(description="When these statistics were calculated")
    window_start: datetime = Field(description="Start of the recent window")
    rewards: list[RewardUsageOut] = Field(description="Usage per reward, most given recently first. "
                                                      "Only rewards that have been given at least once")
    balance_distribution: BalanceDistribution = Field(
        description="How large Nugs rewards are on quests that started in the last `distribution_days` days"
    )
