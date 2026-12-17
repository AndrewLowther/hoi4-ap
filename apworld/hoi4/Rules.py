from typing import Callable
from BaseClasses import CollectionState

from . import Checks_GER
from .Items import done_event_item_name, unlock_item_name

def check_rule(player: int, route: str, check_id: str) -> Callable[[CollectionState], bool]:
    unlock_item = unlock_item_name(check_id)
    alternatives = Checks_GER.route_prerequisites[route][check_id]

    def group_satisfied(state: CollectionState, group) -> bool:
        """
        Has the player completed one of the two (or more) focuses in the grouped checks
        """
        return any(state.has(done_event_item_name(option), player) for option in group)

    def alternative_satisfied(state: CollectionState, alternative) -> bool:
        """
        Has the player completed all of the alternative groups
        """
        return all(group_satisfied(state, group) for group in alternative)

    def rule(state: CollectionState) -> bool:
        """
        Call the conditions check to see if the rule passes
        """
        return state.has(unlock_item, player) and any(
            alternative_satisfied(state, alternative) for alternative in alternatives
        )

    return rule