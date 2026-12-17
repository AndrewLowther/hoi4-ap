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

class Goal(Choice):
    """
    What you have to do to finish the seed

    Conquer Country: defeat the target country.
    Complete Focus Tree: complete every check on your route.
    """
    display_name = "Goal"
    option_conquer_country = 0
    option_complete_focus_tree = 1
    default = 0

class TargetCountry(Choice):
    """
    The country to conquer when the goal is Conquer Country

    Luxembourg is mostly there to make testing quick.
    """
    display_name = "Target Country"
    option_great_britain = 0
    option_soviet_union = 1
    option_luxembourg = 2
    default = 0

hoi4_options_groups = [
    OptionGroup("Gameplay Options", [
        Route,
    ]),
    OptionGroup("Goal Options", [
        Goal,
        TargetCountry,
    ]),
]

@dataclass
class HOI4Options(PerGameCommonOptions):
    route: Route

    goal: Goal
    target_country: TargetCountry
