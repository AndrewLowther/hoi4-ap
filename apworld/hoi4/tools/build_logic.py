"""
Turn each route's checks into logic: which checks must be done before another can be.

Usage: build_logic.py <folder with the *focus_l_english.yml files>
Reads foci.json and routes.json from the current folder, writes logic.json.

The *focus_l_english.yml files can be found within the game's localisation folder,
on windows that's typically:
C:\Program Files (x86)\Steam\steamapps\common\Hearts of Iron IV\localisation\{language}
In this mod's case, the chosen language is English
"""
import glob
import json
import os
import re
import sys

LOCALISATION_LINE = re.compile(r'^\s*([A-Za-z0-9_.]+):\d*\s+"(.*?)"\s*(?:#.*)?$', re.MULTILINE)
WHOLE_PLACEHOLDER = re.compile(r"\$(\w+)\$")
COUNTRY_NAME_PLACEHOLDER = re.compile(r"\[([A-Z]{3})\.GetNameDef\]")

def load_localisation(folder):
    display_text = {}
    for path in glob.glob(os.path.join(folder, "*focus_l_english.yml")):
        with open(path, encoding="utf-8-sig") as localisation_file:
            display_text.update(LOCALISATION_LINE.findall(localisation_file.read()))
    return display_text

def readable_name(focus_id, display_text):
    """
    The focus's display name with simple placeholders resolved, or its id if any placeholder is left.
    """
    name = display_text.get(focus_id, focus_id)
    placeholder = WHOLE_PLACEHOLDER.fullmatch(name)
    if placeholder and placeholder.group(1) in display_text:
        name = display_text[placeholder.group(1)]
    name = COUNTRY_NAME_PLACEHOLDER.sub(lambda match: match.group(1), name)
    return focus_id if "$" in name or "[" in name else name

def prune_unreachable(checks, focuses):
    """
    Drop checks that have no usable prerequisite alternative until nothing changes.
    """
    pruned_ids = []
    while True:
        check_of_focus = {focus_id: check["focus_ids"][0] for check in checks for focus_id in check["focus_ids"]}
        kept = []
        for check in checks:
            check_id = check["focus_ids"][0]
            alternatives = []
            for focus_id in check["focus_ids"]:
                groups = []
                for prerequisite_group in focuses[focus_id]["prerequisite_groups"]:
                    options = sorted({
                        check_of_focus[prerequisite] for prerequisite in prerequisite_group
                        if prerequisite in check_of_focus and check_of_focus[prerequisite] != check_id
                    })
                    if not options:
                        break
                    groups.append(options)
                else:
                    if groups not in alternatives:
                        alternatives.append(groups)
            if alternatives:
                kept.append({**check, "prerequisite_alternatives": alternatives})
            else:
                pruned_ids.append(check_id)
        if len(kept) == len(checks):
            return kept, pruned_ids
        checks = kept

def find_cycle(logic_checks):
    """
    Return a list of check ids forming a prerequisite cycle, or None.
    """
    by_id = {check["check_id"]: check for check in logic_checks}
    visit_state = {}

    def visit(check_id, path):
        if visit_state.get(check_id) == "in progress":
            return path + [check_id]
        if visit_state.get(check_id) == "done":
            return None
        visit_state[check_id] = "in progress"
        for alternative in by_id[check_id]["prerequisite_alternatives"]:
            for group in alternative:
                for option in group:
                    cycle = visit(option, path + [check_id])
                    if cycle:
                        return cycle
        visit_state[check_id] = "done"
        return None

    for check_id in by_id:
        cycle = visit(check_id, [])
        if cycle:
            return cycle
    return None

def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    display_text = load_localisation(sys.argv[1])
    with open("foci.json") as foci_file:
        focuses = {focus["focus_id"]: focus for focus in json.load(foci_file)}
    with open("routes.json", encoding="utf-8") as routes_file:
        routes = json.load(routes_file)

    logic = {}
    for route, route_checks in routes.items():
        kept, pruned_ids = prune_unreachable([{"focus_ids": check["focus_ids"]} for check in route_checks], focuses)
        logic_checks = [
            {
                "check_id": check["focus_ids"][0],
                "display_name": " / ".join(readable_name(focus_id, display_text) for focus_id in check["focus_ids"]),
                "focus_ids": check["focus_ids"],
                "prerequisite_alternatives": check["prerequisite_alternatives"],
            }
            for check in kept
        ]
        cycle = find_cycle(logic_checks)
        if cycle:
            sys.exit(f"{route}: prerequisite cycle {cycle}")
        start_check_ids = [
            check["check_id"] for check in logic_checks
            if any(not alternative for alternative in check["prerequisite_alternatives"])
        ]
        logic[route] = {
            "checks": logic_checks,
            "start_check_ids": start_check_ids
        }
        print(f"{route}: {len(logic_checks)} checks, {len(start_check_ids)} start checks, pruned {len(pruned_ids)}")
    with open("logic.json", "w", encoding="utf-8") as logic_file:
        json.dump(logic, logic_file, indent=4, ensure_ascii=False)

if __name__ == "__main__":
    main()
