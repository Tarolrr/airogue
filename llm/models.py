from typing import Any, Dict, List, Union

from colored import attr, fg

from pydantic import BaseModel, Field, field_validator


# Missing models needed by test fixtures
class GenerationContext(BaseModel):
    """Context for LLM content generation"""
    user_input: str
    preferences: Dict[str, Any] = {}


class Theme(BaseModel):
    """Theme for world generation"""
    name: str
    description: str
    mood: str = "neutral"


class Plot(BaseModel):
    """Plot/story for world generation"""
    summary: str
    objectives: List[str] = []
    setting_details: str = ""


FALLBACK_SYMBOL = "?"


class Item(BaseModel):
    name: str
    ascii_symbol: str = Field(description="A single printable ASCII character representing the item")
    description: str
    mechanic: str = ""
    rarity: str = "common"

    @field_validator("ascii_symbol", mode="before")
    @classmethod
    def _single_printable_ascii(cls, value: Any) -> str:
        """LLMs return empty, multi-character or non-ASCII symbols; the game needs exactly one."""
        text = str(value).strip() if value is not None else ""
        char = text[:1]
        return char if char and 32 < ord(char) < 127 else FALLBACK_SYMBOL

    def __str__(self):
        return f"[{self.ascii_symbol}] {self.name}: {self.description}"


class Items(BaseModel):
    items: List[Item]

    def to_string(self, enable_formatting=True):
        def fmt(s):
            if enable_formatting:
                return fg("green") + attr("bold") + s + attr("reset")
            else:
                return s
        return fmt("- ") + fmt("\n- ").join([str(i) for i in self.items])
    
    def __str__(self):
        return self.to_string(enable_formatting=False)


class GameMechanic(BaseModel):
    name: str
    description: str
    rules: str = ""

    def __str__(self):
        return f"{self.name}: {self.description}"


class GameMechanics(BaseModel):
    mechanics: List[GameMechanic]

    def __str__(self):
        return "- " + "\n- ".join(str(m) for m in self.mechanics)


class Themes(BaseModel):
    themes: List[str] = Field(min_length=10, max_length=10)


class Action(BaseModel):
    name: str
    description: str
    def __init__(self, name, args):
        self.name = name
        self.args = args
        self.function = get_action_function(name)

    def execute(self):
        # Execute the corresponding function from slots.py
        self.function(**self.args)

class Pipeline(BaseModel):
    def __init__(self, actions):
        self.actions = actions  # List of Action objects

    def trigger(self):
        for action in self.actions:
            action.execute()


class ComponentModel(BaseModel):
    name: str
    attributes: Dict[str, Any] = {}
    pipelines: List[Action] = []


class EntityModel(BaseModel):
    uid: Union[str, int, object] = Field(default_factory=object)
    components: List[ComponentModel] = []



class WorldModel(BaseModel):
    theme: str
    title: str
    plot: str
    mechanics: GameMechanics
    items: Items
    global_entities: Dict[str, EntityModel] = {}

    def to_string(self, enable_formatting=True):
        def fmt(s):
            if enable_formatting:
                return fg("green") + attr("bold") + s + attr("reset")
            else:
                return s

        ret  = fmt("Theme: ") + self.theme + "\n\n"
        ret += fmt("Title: ") + self.title + "\n\n"
        ret += fmt("Plot: ") + self.plot  + "\n\n"

        ret += fmt("Game mechanics:\n")
        for line in self.mechanics.mechanics:
            ret += fmt("- ") + str(line) + "\n"

        ret += fmt("Items:\n")
        ret += self.items.to_string(enable_formatting=enable_formatting)

        return ret

    def __str__(self) -> str:
        return self.to_string(enable_formatting=False)
    
    def print(self):
        print(self.to_string(enable_formatting=True))
