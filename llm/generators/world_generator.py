"""
World generator module that provides functionality for generating game worlds.
This module orchestrates the generation process using specialized generators
for themes, plots, mechanics, and items.
"""
from typing import Any, Dict, List, Optional

from config.schema import LLMSettings

from .base import DEFAULT_MODEL, BaseGenerator
from .theme_generator import ThemeGenerator
from .title_generator import TitleGenerator
from .plot_generator import PlotGenerator
from .mechanics_generator import MechanicsGenerator
from .item_generator import ItemGenerator
from ..models import WorldModel


# Removed SelectRandomThemeParser - now in ThemeGenerator


class WorldGenerator(BaseGenerator):
    """Generator for complete game worlds including theme, plot, mechanics and items.
    This class orchestrates the generation process using specialized generators."""
    
    def __init__(
        self,
        api_key: Optional[str] = None,
        model: str = DEFAULT_MODEL,
        temperature: float = 1.0,
        *,
        settings: Optional[LLMSettings] = None,
    ):
        """Create the orchestrator; all sub-generators share this generator's chat model.

        Pass ``settings`` (from the application config) or the legacy
        ``api_key``/``model``/``temperature`` OpenAI arguments.
        """
        super().__init__(api_key, model, temperature, settings=settings)
        self.design_doc = ""

        self.theme_generator = ThemeGenerator(settings=self.settings, parent=self)
        self.title_generator = TitleGenerator(settings=self.settings, parent=self)
        self.plot_generator = PlotGenerator(settings=self.settings, parent=self)
        self.mechanics_generator = MechanicsGenerator(settings=self.settings, parent=self)
        self.item_generator = ItemGenerator(settings=self.settings, parent=self)

    def generate_themes(self) -> Dict[str, List[str]]:
        """
        Generate a list of potential game themes.
        
        Returns:
            Dictionary with a 'themes' key containing a list of theme strings.
        """
        # Generate 5 themes and return as a dictionary
        themes = []
        for _ in range(5):
            themes.append(self.theme_generator.generate_single())
        
        return {"themes": themes}
    
    def generate_title(self, theme: str) -> str:
        """
        Generate a title based on a theme.
        
        Args:
            theme: The game theme.
            
        Returns:
            String containing the generated title.
        """
        title = self.title_generator.generate(theme)
        self.design_doc += f"Theme: {theme}\n"
        self.design_doc += f"Title: {title}\n"
        return title
    
    def generate_plot(self, theme: str, title: str) -> str:
        """
        Generate a plot based on a theme and title.
        
        Args:
            theme: The game theme.
            title: The game title.
            
        Returns:
            String containing the generated plot.
        """
        plot = self.plot_generator.generate(theme, title)
        self.design_doc += f"Plot: {plot}\n"
        return plot
    
    def generate_game_mechanics(self, theme: str, title: str, plot: str) -> List[Dict[str, str]]:
        """
        Generate game mechanics based on theme, title and plot.
        
        Args:
            theme: The game theme.
            title: The game title.
            plot: The game plot.
            
        Returns:
            List of game mechanic dictionaries.
        """
        mechanics = self.mechanics_generator.generate(theme, title, plot)
        
        self.design_doc += f"Game Mechanics: {len(mechanics)} mechanics generated\n"
        for m in mechanics:
            self.design_doc += f"- {m['name']}: {m['description']}\n"
        
        return mechanics
    
    def generate_items(self, mechanics: List[Dict[str, str]]) -> List[Dict[str, Any]]:
        """
        Generate game items based on mechanics.
        
        Args:
            mechanics: List of game mechanic dictionaries.
            
        Returns:
            List of item dictionaries.
        """
        items = self.item_generator.generate(mechanics)
        
        self.design_doc += f"Items: {len(items)} items generated\n"
        for item in items:
            self.design_doc += f"- {item['name']} [{item.get('ascii_symbol', '?')}]: {item['description']}\n"
        
        return items
    
    def generate(self, context: Optional[str] = None) -> WorldModel:
        """
        Generate a complete game world.
        
        Returns:
            WorldModel object containing all generated content.
        """
        # Get a theme - select one from the generated themes
        theme = self.theme_generator.generate(context=context)
        
        # Generate title
        title = self.title_generator.generate(theme)
        
        # Generate plot
        plot = self.plot_generator.generate(theme, title)
        
        # Generate game mechanics
        mechanics = self.mechanics_generator.generate(theme, title, plot)
        
        # Generate items using the game mechanics
        items = self.item_generator.generate(mechanics)
        
        # Create and return the world model
        return WorldModel(
            theme=theme,
            title=title,
            plot=plot,
            mechanics={"mechanics": mechanics},
            items={"items": items}
        )
