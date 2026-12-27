"""World generator wrapper for backward compatibility.

This module wraps the new modular world generator for backward compatibility.
It uses the same interface as the original World class but delegates to the
WorldGenerator class for the actual generation logic.
"""
import logging
import os
from typing import Any, Dict, List, Optional, Union

from colored import attr, fg

from .models import GameMechanics, Items, Themes, WorldModel
from .generators.world_generator import WorldGenerator

logger = logging.getLogger(__name__)


class World:
    """World generator class for backward compatibility.
    
    This class maintains the same interface as the original World class but
    delegates to the WorldGenerator class for the actual generation logic.
    """
    
    def __init__(self, setting: Any, api_key: Optional[str] = None):
        """Initialize the World generator.
        
        Args:
            setting: Game setting (maintained for backward compatibility).
            api_key: Optional OpenAI API key. If None, uses OPENAI_API_KEY environment variable.
        """
        self.setting = setting
        self.setting_details = ""
        self.design_doc = ""
        
        # Create the actual generator
        self.generator = WorldGenerator(api_key=api_key)
        
        # Create the chat model now so a missing API key fails at construction.
        logger.debug("chat model: %s", self.generator.llm)

    def theme(self) -> str:
        """Generate a theme for the game.
        
        Returns:
            A string representing the theme.
        """
        # Use the generator's theme generation functionality
        themes_result = self.generator.generate_themes()
        theme = themes_result["themes"][0] if isinstance(themes_result, dict) else themes_result
        return theme
    
    def generate_title(self, theme: str) -> str:
        """Generate a title based on the theme.
        
        Args:
            theme: The theme for the game.
            
        Returns:
            A string representing the title.
        """
        title = self.generator.generate_title(theme)
        self.design_doc += f"Theme: {theme}\n"
        self.design_doc += f"Title: {title}\n"
        return title
    
    def generate_plot(self, theme: str, title: str) -> str:
        """Generate a plot based on the theme and title.
        
        Args:
            theme: The theme for the game.
            title: The title of the game.
            
        Returns:
            A string representing the plot.
        """
        plot = self.generator.generate_plot(theme, title)
        self.design_doc += f"Plot: {plot}\n"
        return plot
    
    def generate_game_mechanics(self, theme: str, title: str, plot: str) -> List[Dict[str, str]]:
        """Generate game mechanics based on the theme, title, and plot.
        
        Args:
            theme: The theme for the game.
            title: The title of the game.
            plot: The plot of the game.
            
        Returns:
            A list of game mechanics.
        """
        return self.generator.generate_game_mechanics(theme, title, plot)
    
    def generate_items(self, game_mechanic: Union[Dict[str, str], GameMechanics]) -> List[Dict[str, Any]]:
        """Generate items based on a game mechanic.
        
        Args:
            game_mechanic: A game mechanic object or dictionary.
            
        Returns:
            A list of items.
        """
        # The generator takes a list of mechanic dictionaries.
        if isinstance(game_mechanic, GameMechanics):
            mechanics = [m.model_dump() for m in game_mechanic.mechanics]
        elif isinstance(game_mechanic, dict):
            mechanics = [game_mechanic]
        else:
            mechanics = list(game_mechanic)
        return self.generator.generate_items(mechanics)
    
    def generate_world(self) -> WorldModel:
        """Generate a complete world model.
        
        Returns:
            A WorldModel object containing the generated world.
        """
        # Directly delegate to the generator
        return self.generator.generate()

    def print_world(self, theme, title, plot, mechanics, items):
        print(fg("green") + attr("bold") + "Theme: " + attr("reset"), end="")
        print(fg("white") + theme)
        print(attr("reset"))
        print()

        print(fg("green") + attr("bold") + "Title: " + attr("reset"), end="")
        print(fg("white") + title)
        print(attr("reset"))
        print()

        print(fg("green") + attr("bold") + "Plot: " + attr("reset"), end="")
        print(fg("white") + plot)
        print(attr("reset"))
        print()

        print(fg("green") + attr("bold") + "Game mechanics:", end="")
        print(attr("reset"))
        for line in mechanics:
            print(fg("yellow") + "- ", end="")
            print(fg("white") + str(line))
            print(attr("reset"))
        print()

        print(fg("green") + attr("bold") + "Items:", end="")
        print(attr("reset"))
        for line in items:
            print(fg("yellow") + "- ", end="")
            print(fg("white") + str(line))
            print(attr("reset"))
        print()

        # print(fg("cyan") + "  - ", end="")
        # print(fg("blue") + str(item))
