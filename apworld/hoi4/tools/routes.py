"""
Work out which focuses are always reachable on each route.

Usage: routes.py   (reads foci.json and names.json from the current folder, writes routes.json)

Determine whichs checks are reachable from a specific path in the focus tree.
This is limited to Germany at the moment, so it probably needs a less generic name
but this will do for now.
"""
import functools
import json

IDEOLOGY_CHOICES = {
    "fascist": {"GER_remilitarize_the_rhineland"},
    "monarchist": {"GER_oppose_hitler_ww", "GER_monarchist_sentiment"},
    "communist": {"GER_oppose_hitler_ww", "GER_start_the_proletarian_revolution"},
}

# Without the Götterdämmerung DLC the opposition path is this older, smaller branch; with it, it is never used.
OLD_OPPOSE_HITLER_ROUTE = "GER_oppose_hitler"

def load_focuses():
    with open("foci.json") as foci_file:
        return {focus["focus_id"]: focus for focus in json.load(foci_file)}

def build_exclusion_map(focuses):
    """
    Build a map of focus exclusions.

    For example the opposite hitler route blocks off the rhineland focus.
    """
    excludes = {focus_id: set(focus["mutually_exclusive"]) for focus_id, focus in focuses.items()}
    for focus_id in list(excludes):
        for excluded_id in excludes[focus_id]:
            excludes[excluded_id].add(focus_id)
    return excludes


def make_required_ancestors(focuses):
    """
    Return a function giving the focuses that must be completed before a focus, whichever alternative is used.
    So we can properly gate focuses based on pre-reqs
    """

    @functools.lru_cache(None)
    def required_ancestors(focus_id):
        required = frozenset()
        for prerequisite_group in focuses[focus_id]["prerequisite_groups"]:
            options = [required_ancestors(option) | {option} for option in prerequisite_group]
            if options:
                required = required | frozenset.intersection(*options)
        return required

    return required_ancestors

def find_checks_for_route(route_choices, focuses, excludes, required_ancestors, old_branch):
    banned = set().union(*(excludes[choice] for choice in route_choices)) - route_choices
    reachable = {
        focus_id for focus_id in focuses
        if focus_id not in old_branch and focus_id not in banned
        and not ((required_ancestors(focus_id) | {focus_id}) & banned)
    }

    def still_excludes(focus_id):
        return {other for other in excludes[focus_id] if other in reachable}

    def is_behind_later_split(focus_id):
        return any(still_excludes(ancestor) and ancestor not in route_choices
                   for ancestor in required_ancestors(focus_id))

    checks = []
    already_grouped = set()
    for focus_id in sorted(reachable):
        if focus_id in already_grouped or is_behind_later_split(focus_id):
            continue
        group = {focus_id} | still_excludes(focus_id)
        to_visit = list(group)
        while to_visit:
            for other in still_excludes(to_visit.pop()):
                if other not in group:
                    group.add(other)
                    to_visit.append(other)
        if any(is_behind_later_split(member) for member in group):
            continue
        already_grouped |= group
        checks.append(sorted(group))
    return checks

def main():
    focuses = load_focuses()
    with open("names.json", encoding="utf-8") as names_file:
        display_names = json.load(names_file)
    excludes = build_exclusion_map(focuses)
    required_ancestors = make_required_ancestors(focuses)
    old_branch = {
        focus_id for focus_id in focuses
        if focus_id == OLD_OPPOSE_HITLER_ROUTE or OLD_OPPOSE_HITLER_ROUTE in required_ancestors(focus_id)
    }

    routes = {}
    for route, choices in IDEOLOGY_CHOICES.items():
        groups = find_checks_for_route(choices, focuses, excludes, required_ancestors, old_branch)
        routes[route] = [
            {
                "focus_ids": group,
                "display_names": [display_names[focus_id] or focus_id for focus_id in group],
                "is_exclusive_group": len(group) > 1,
            }
            for group in groups
        ]
        exclusive_groups = sum(len(group) > 1 for group in groups)
        print(f"{route}: {len(groups)} checks, {exclusive_groups} of them exclusive groups")
    with open("routes.json", "w", encoding="utf-8") as routes_file:
        json.dump(routes, routes_file, indent=4, ensure_ascii=False)

if __name__ == "__main__":
    main()
