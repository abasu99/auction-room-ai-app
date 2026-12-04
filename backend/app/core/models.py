from typing import Literal

from pydantic import BaseModel, Field

Role = Literal["bowler", "batter", "keeper", "all-rounder"]
Phase = Literal["powerplay", "middle", "death"]


class PlayerProfile(BaseModel):
    role: Role | None = None
    phase: Phase | None = None
    budget_cap_cr: float | None = Field(default=None, gt=0, le=1000)
    overseas: bool | None = None
    bowling_style: Literal["pace", "spin"] | None = None
    batting_hand: Literal["left", "right"] | None = None
    history_seasons: int | None = Field(default=None, ge=2, le=10)
    clarification: str | None = None


class Player(BaseModel):
    player_id: str
    name: str
    country: str
    is_overseas: bool
    role: Role
    batting_hand: str
    bowling_style: str
    base_price_cr: float = Field(gt=0)
    age: int | None = None


class SquadMember(BaseModel):
    player_id: str
    name: str
    role: Role | None = None
    is_overseas: bool


class Franchise(BaseModel):
    id: str
    purse_cr: float = Field(ge=0)
    overseas_count: int = Field(ge=0)
    squad: list[SquadMember]


class Usage(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0
