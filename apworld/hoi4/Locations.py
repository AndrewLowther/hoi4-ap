from BaseClasses import Location

from . import Checks_GER

# Victory location name, needs no ID, just for the goal
VICTORY_LOCATION_NAME = "Victory"

class HOI4Location(Location):
    game = "Hearts of Iron IV"

def location_name(check_id: str) -> str:
    return f"Complete: {Checks_GER.checks[check_id].display_name}"

def done_event_location_name(check_id: str) -> str:
    """
    Locked event items
    For the logic only, returns 'this check is done'
    """
    return f"Done: {Checks_GER.checks[check_id].display_name}"

location_name_to_id = {
    location_name(check_id): check.code for check_id, check in Checks_GER.checks.items()
}