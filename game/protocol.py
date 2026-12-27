"""Wire format shared by every client (TCOD, web): commands in, snapshots out."""
from __future__ import annotations

from typing import Annotated, Literal, Union

from pydantic import BaseModel, Field


class Cell(BaseModel):
    x: int
    y: int
    ch: str = Field(description="One character to draw")
    fg: tuple[int, int, int] = (255, 255, 255)


class Snapshot(BaseModel):
    """Everything a client needs to draw one frame."""

    width: int
    height: int
    cells: list[Cell]
    player: tuple[int, int]
    title: str = ""
    theme: str = ""
    plot: str = ""
    mechanics: list[str] = []
    messages: list[str] = []
    inventory: list[str] = []
    turn: int = 0
    items_total: int = 0
    items_collected: int = 0
    finished: bool = False
    version: int = Field(default=0, description="Increases on every state change")


class MoveCommand(BaseModel):
    type: Literal["move"]
    dx: int = Field(ge=-1, le=1)
    dy: int = Field(ge=-1, le=1)


class WaitCommand(BaseModel):
    type: Literal["wait"]


Command = Annotated[Union[MoveCommand, WaitCommand], Field(discriminator="type")]


class CommandEnvelope(BaseModel):
    command: Command
