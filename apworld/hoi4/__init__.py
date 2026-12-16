from worlds.AutoWorld import WebWorld, World

from .Options import hoi4_options_groups, HOI4Options
from . import components

class Hoi4WebWorld(WebWorld):
    theme = "stone"

    option_groups = hoi4_options_groups

class Hoi4World(World):
    """
    Hearts of Iron IV for Archipelago. Conquer the multiworld.
    """

    game = "Hearts of Iron IV"
    web = Hoi4WebWorld()

    item_name_to_id = {}
    location_name_to_id = {}

    options_dataclass = HOI4Options
    options: HOI4Options

    def fill_slot_data(self):
        return {
            "route": self.options.route.current_key
        }
