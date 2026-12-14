"""Validation schemas for eFootball Match Room sharing."""

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

_DIGITS_RE = re.compile(r"^\d{1,16}$")


class CreateRoomBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    roomId: str = Field(..., min_length=1, max_length=16)
    roomType: Literal["1v1", "3v3"]
    playType: Literal["golden_goal", "standard"]

    @field_validator("roomId", mode="before")
    @classmethod
    def clean_room_id(cls, v: object) -> str:
        if not isinstance(v, str):
            raise ValueError("Room ID must be a string of digits")
        cleaned = re.sub(r"\s+", "", v)
        if not _DIGITS_RE.fullmatch(cleaned):
            raise ValueError("Room ID must contain only digits (1 to 16 characters)")
        return cleaned

    @field_validator("roomType", mode="before")
    @classmethod
    def normalize_room_type(cls, v: object) -> str:
        if not isinstance(v, str):
            raise ValueError("roomType must be 1v1 or 3v3")
        return v.strip().lower()

    @field_validator("playType", mode="before")
    @classmethod
    def normalize_play_type(cls, v: object) -> str:
        if not isinstance(v, str):
            raise ValueError("playType must be golden_goal or standard")
        normalized = v.strip().lower().replace(" ", "_").replace("-", "_")
        if normalized in ("golden_goal", "goldengoal"):
            return "golden_goal"
        if normalized == "standard":
            return "standard"
        raise ValueError("playType must be golden_goal or standard")


class CreateRoom(BaseModel):
    body: CreateRoomBody


class RoomValidation:
    create_room = CreateRoom
