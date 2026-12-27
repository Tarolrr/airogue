"""Built-in sample world used when no LLM backend is configured."""
from __future__ import annotations

from .models import GameMechanic, GameMechanics, Item, Items, WorldModel


def sample_world() -> WorldModel:
    """A small hand-written world so the game runs without any LLM or network."""
    return WorldModel(
        theme="A flooded clockwork crypt where old machines still dream",
        title="Gears of the Drowned Crypt",
        plot=(
            "You descend into a crypt whose automata kept ticking after their makers drowned. "
            "Recover every relic before the water reaches the last gear."
        ),
        mechanics=GameMechanics(
            mechanics=[
                GameMechanic(name="Relic hunt", description="Walk over relics to collect them; collect all to win."),
                GameMechanic(name="Rising water", description="Every step costs time; the crypt does not wait."),
                GameMechanic(name="Clockwork walls", description="Walls are solid and never move."),
            ]
        ),
        items=Items(
            items=[
                Item(name="Brass Cog", ascii_symbol="o", description="A warm cog that still turns by itself.", mechanic="Relic hunt"),
                Item(name="Tide Key", ascii_symbol="k", description="Opens nothing, yet everyone wants it.", mechanic="Relic hunt", rarity="uncommon"),
                Item(name="Oil Flask", ascii_symbol="!", description="Smells of old machines.", mechanic="Rising water"),
                Item(name="Pocket Watch", ascii_symbol="%", description="Ticks backwards.", mechanic="Rising water", rarity="rare"),
                Item(name="Spring Coil", ascii_symbol="~", description="Wants to leap out of your hand.", mechanic="Clockwork walls"),
                Item(name="Lens", ascii_symbol="0", description="Shows gears inside the stone.", mechanic="Clockwork walls", rarity="uncommon"),
            ]
        ),
    )
