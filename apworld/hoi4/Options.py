from dataclasses import dataclass

from Options import Choice, PerGameCommonOptions, OptionGroup

class Route(Choice):
    """
    German focus path for the seed, dictates which checks are active

    Fascist: the Hitler path.
    Monarchist: oppose Hitler, then the monarchist branch (needs the Götterdämmerung DLC).
    Communist: oppose Hitler, then the proletarian revolution branch (needs the Götterdämmerung DLC).
    """
    display_name = "Route"
    option_fascist = 0
    option_monarchist = 1
    option_communist = 2
    default = 0

hoi4_options_groups = [
    OptionGroup("Gameplay Options", [
        Route,
    ]),
]

@dataclass
class HOI4Options(PerGameCommonOptions):
    route: Route
