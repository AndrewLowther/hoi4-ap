from typing import ClassVar, Optional

from worlds.AutoWorld import WebWorld, World
from BaseClasses import ItemClassification, Region

from .Goals import GOAL_COUNTRY_TAGS
from .Rules import check_rule
from .Options import hoi4_options_groups, HOI4Options
from .Items import HOI4Item, item_name_to_id, done_event_item_name, unlock_item_name, FILLER_ITEM_NAME, VICTORY_ITEM_NAME
from .Locations import location_name_to_id, HOI4Location, location_name, done_event_location_name, VICTORY_LOCATION_NAME
from .settings_group import HOI4Settings
from . import components, Checks_GER

class HOI4WebWorld(WebWorld):
    theme = "stone"

    option_groups = hoi4_options_groups

class HOI4World(World):
    """
    Hearts of Iron IV for Archipelago. Conquer the multiworld.
    """

    game = "Hearts of Iron IV"
    web = HOI4WebWorld()

    item_name_to_id = item_name_to_id
    location_name_to_id = location_name_to_id

    options_dataclass = HOI4Options
    options: HOI4Options

    settings_key = "hoi4_options"
    settings: ClassVar[HOI4Settings]

    def route(self) -> str:
        return self.options.route.current_key

    def goal(self) -> str:
        return self.options.goal.current_key

    def goal_country_tag(self) -> Optional[str]:
        """
        The country to conquer, or None when the goal isn't a conquest
        """
        if self.goal() != "conquer_country":
            return None
        return GOAL_COUNTRY_TAGS[self.options.target_country.current_key]

    # TODO: Move this logic out into its own file
    def create_regions(self) -> None:
        """
        Create the links between the menu and the game
        everything else will be handled by the checks

        Sphere 1 checks should be the pre-collected starting focuses
        Then from there on it should follow the tree
        """
        menu = Region("Menu", self.player, self.multiworld)
        germany = Region("Germany", self.player, self.multiworld)
        menu.connect(germany)

        for check_id, check_in in ((check_id, Checks_GER.checks[check_id]) for check_id in Checks_GER.route_prerequisites[self.route()]):
            rule = check_rule(self.player, self.route(), check_id)
            location = HOI4Location(self.player, location_name(check_id), check_in.code, germany)
            location.access_rule = rule
            germany.locations.append(location)

            # Ensure other locations can check against "this location is done"
            done_event = HOI4Location(self.player, done_event_location_name(check_id), None, germany)
            done_event.access_rule = rule
            done_event.place_locked_item(
                HOI4Item(done_event_item_name(check_id), ItemClassification.progression, None, self.player)
            )
            germany.locations.append(done_event)

        if self.goal() == "conquer_country":
            # Waging the war needs no unlocks, so the victory is reachable from the start
            victory = HOI4Location(self.player, VICTORY_LOCATION_NAME, None, germany)
            victory.place_locked_item(HOI4Item(VICTORY_ITEM_NAME, ItemClassification.progression, None, self.player))
            germany.locations.append(victory)

        self.multiworld.regions += [menu, germany]

    def create_item(self, name: str) -> HOI4Item:
        classification = ItemClassification.filler if name == FILLER_ITEM_NAME else ItemClassification.progression
        return HOI4Item(name, classification, self.item_name_to_id[name], self.player)

    def create_items(self) -> None:
        starting_checks = Checks_GER.starting_checks[self.route()]
        for check_id in starting_checks:
            self.multiworld.push_precollected(
                self.create_item(unlock_item_name(check_id))
            )

        item_pool = [
            self.create_item(unlock_item_name(check_id))
            for check_id in Checks_GER.route_prerequisites[self.route()]
            if check_id not in starting_checks
        ]
        location_count = len(Checks_GER.route_prerequisites[self.route()])
        item_pool += [self.create_item(FILLER_ITEM_NAME) for _ in range(location_count - len(item_pool))]
        self.multiworld.itempool += item_pool

    def set_rules(self) -> None:
        if self.goal() == "conquer_country":
            self.multiworld.completion_condition[self.player] = lambda state: state.has(VICTORY_ITEM_NAME, self.player)
            return
        # Complete the chosen focus tree
        done_items = [
            done_event_item_name(check_id) for check_id in Checks_GER.route_prerequisites[self.route()]
        ]
        self.multiworld.completion_condition[self.player] = lambda state: all(
            state.has(done_item, self.player) for done_item in done_items
        )

    def filler_item_name(self) -> str:
        return FILLER_ITEM_NAME

    def fill_slot_data(self):
        return {
            "route": self.route(),
            "goal": self.goal(),
            "goal_country_tag": self.goal_country_tag()
        }
