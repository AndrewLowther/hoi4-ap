from BaseClasses import Item

from . import Checks_GER

FILLER_ITEM_NAME = "Political Power"
# Set to some ludicrously high value, this is subject to change
FILLER_ITEM_ID = Checks_GER.BASE_ID + 100_000_000
# Victory item name, needs no ID, just for the goal
VICTORY_ITEM_NAME = "Victory"

class HOI4Item(Item):
    game = "Hearts of Iron IV"

def unlock_item_name(check_id: str) -> str:
    return f"Unlock: {Checks_GER.checks[check_id].display_name}"

def done_event_item_name(check_id: str) -> str:
    """
    Locked event items
    For the logic only, returns 'this check is done'
    """
    return f"Done: {Checks_GER.checks[check_id].display_name}"

item_name_to_id = {
    unlock_item_name(check_id): check.code for check_id, check in Checks_GER.checks.items()
}
item_name_to_id[FILLER_ITEM_NAME] = FILLER_ITEM_ID