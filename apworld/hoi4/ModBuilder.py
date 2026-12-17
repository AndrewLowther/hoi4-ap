"""
Build the Hearts of Iron IV mod for one route, from the player's own game files.

Nothing from the vanilla tree is shipped: the gated copy of common/national_focus/germany.txt is written here, on the
player's machine, from the file in their own install. Only the standard library is used.

    build_mod(route, goal_country_tag, checks_module)
    needs_rebuild(route, goal_country_tag)

`checks_module` is the world's Checks module.
`user_folder` is Documents/Paradox Interactive/Hearts of Iron IV.
"""
import hashlib
import json
import os
import re
from typing import Dict, List, NamedTuple, Optional, Tuple

from . import HOI4World

BUILDER_VERSION = 5
MOD_NAME = "ap_hoi4"
POLITICAL_POWER_PER_FILLER = 50
FOCUS_TREE_PATH = os.path.join("common", "national_focus", "germany.txt")

FOCUS_BLOCK_START = re.compile(r"(?<![\w])focus\s*=\s*\{")
FOCUS_ID_CHARACTERS = re.compile(r"[\w@]+")

# These aren't checks, and selecting them locks you out
# of your chosen path
OFF_ROUTE_FOCUSES: Dict[str, List[str]] = {
    "fascist": ["GER_oppose_hitler", "GER_oppose_hitler_ww"],
    "monarchist": ["GER_remilitarize_the_rhineland", "GER_start_the_proletarian_revolution"],
    "communist": ["GER_monarchist_sentiment", "GER_remilitarize_the_rhineland"],
}

class BuildResult(NamedTuple):
    mod_folder: str
    gated_focus_count: int
    check_count: int

def find_install_folder() -> Optional[str]:
    folder = HOI4World.settings.game_folder
    if folder and os.path.isfile(os.path.join(folder, FOCUS_TREE_PATH)):
        return folder
    return None

def find_user_folder() -> Optional[str]:
    folder = os.path.expanduser(HOI4World.settings.mods_folder)
    if os.path.isdir(folder):
        return folder
    return None

def file_hash(path: str) -> str:
    with open(path, "rb") as file:
        return hashlib.sha256(file.read()).hexdigest()

def needs_rebuild(route: str, goal_country_tag: Optional[str]) -> bool:
    manifest_path = os.path.join(find_user_folder(), "mod", MOD_NAME, "ap_manifest.json")
    try:
        with open(manifest_path) as manifest_file:
            manifest = json.load(manifest_file)
    except (OSError, ValueError):
        return True
    return (manifest.get("builder_version") != BUILDER_VERSION
            or manifest.get("route") != route
            or manifest.get("goal_country_tag") != goal_country_tag
            or manifest.get("focus_tree_sha256") != file_hash(os.path.join(find_install_folder(), FOCUS_TREE_PATH)))

# ---- reading and gating the focus tree ---------------------------------------------------------------------------

def find_closing_brace(text: str, opening_brace_index: int) -> int:
    """
    Index of the '}' matching the '{' at opening_brace_index, skipping comments and quoted strings.
    """
    depth = 0
    index = opening_brace_index
    while index < len(text):
        character = text[index]
        if character == "#":
            while index < len(text) and text[index] != "\n":
                index += 1
            continue
        if character == '"':
            index += 1
            while index < len(text) and text[index] != '"':
                index += 1
        elif character == "{":
            depth += 1
        elif character == "}":
            depth -= 1
            if depth == 0:
                return index
        index += 1
    raise ValueError("unbalanced braces in the focus tree")

def find_top_level_keys(text: str, start: int, end: int, key: str) -> List[Tuple[int, int]]:
    """
    For each `key =` directly inside text[start:end].
    """
    found = []
    depth = 0
    index = start
    key_pattern = re.compile(re.escape(key) + r"\s*=\s*")
    while index < end:
        character = text[index]
        if character == "#":
            while index < end and text[index] != "\n":
                index += 1
            continue
        if character == '"':
            index += 1
            while index < end and text[index] != '"':
                index += 1
        elif character == "{":
            depth += 1
        elif character == "}":
            depth -= 1
        elif depth == 0 and (index == start or not (text[index - 1].isalnum() or text[index - 1] == "_")):
            match = key_pattern.match(text, index)
            if match:
                found.append((index, match.end()))
        index += 1
    return found

def add_unlock_gates(tree_text: str, check_of_focus: Dict[str, str], route: str) -> Tuple[str, int]:
    """
    Add `has_country_flag = ap_unlock_<check>` to the `available` block of every focus in check_of_focus.
    """
    insertions = []
    gated_focus_ids = set()
    for match in FOCUS_BLOCK_START.finditer(tree_text):
        line_start = tree_text.rfind("\n", 0, match.start()) + 1
        if "#" in tree_text[line_start:match.start()]:
            continue
        block_start = match.end() - 1
        block_end = find_closing_brace(tree_text, block_start)
        id_keys = find_top_level_keys(tree_text, block_start + 1, block_end, "id")
        if not id_keys:
            continue
        focus_id = FOCUS_ID_CHARACTERS.match(tree_text, id_keys[0][1]).group(0)
        if focus_id in check_of_focus:
            condition = f"has_country_flag = ap_unlock_{check_of_focus[focus_id]}"
        elif focus_id in OFF_ROUTE_FOCUSES[route]:
            condition = "always = no"
        else:
            continue
        available_keys = find_top_level_keys(tree_text, block_start + 1, block_end, "available")
        if available_keys:
            available_brace = tree_text.index("{", available_keys[0][1] - 1)
            insertions.append((available_brace + 1, f"\n\t\t\t# AP gate\n\t\t\t{condition}"))
        else:
            insertions.append((id_keys[0][1] + len(focus_id), f"\n\t\tavailable = {{ {condition} }} # AP gate"))
        gated_focus_ids.add(focus_id)
    missing = set(check_of_focus) - gated_focus_ids
    if missing:
        raise ValueError(f"focuses not found in your germany.txt (is the game version different?): {sorted(missing)}")
    for index, inserted_text in sorted(insertions, reverse=True):
        tree_text = tree_text[:index] + inserted_text + tree_text[index:]
    return tree_text, len(gated_focus_ids)

# ---- the other mod files ------------------------------------------------------------------------------------------

def poll_effect_text(focus_ids_of_check: Dict[str, List[str]], goal_country_tag: Optional[str]) -> str:
    lines = ["# GENERATED by the client - do not edit by hand.", "ap_poll = {"]
    for check_id, focus_ids in focus_ids_of_check.items():
        lines += ["\tif = {",
                  "\t\tlimit = {",
                  f"\t\t\tNOT = {{ has_country_flag = ap_done_{check_id} }}"]
        if len(focus_ids) == 1:
            lines.append(f"\t\t\thas_completed_focus = {focus_ids[0]}")
        else:
            lines.append("\t\t\tOR = {")
            lines += [f"\t\t\t\thas_completed_focus = {focus_id}" for focus_id in focus_ids]
            lines.append("\t\t\t}")
        lines += ["\t\t}",
                  f"\t\tset_country_flag = ap_done_{check_id}",
                  f'\t\tlog = "AP_CHECK {check_id}"',
                  "\t}"]
    if goal_country_tag:
        lines += ["\tif = {",
                  "\t\tlimit = {",
                  "\t\t\tNOT = { has_country_flag = ap_goal_done }",
                  "\t\t\tOR = {",
                  f"\t\t\t\t{goal_country_tag} = {{ is_subject_of = GER }}",
                  f"\t\t\t\t{goal_country_tag} = {{",
                  "\t\t\t\t\thas_capitulated = yes",
                  "\t\t\t\t\thas_war_with = GER",
                  "\t\t\t\t}",
                  "\t\t\t\tAND = {",
                  "\t\t\t\t\thas_country_flag = ap_goal_war_seen",
                  f"\t\t\t\t\t{goal_country_tag} = {{ exists = no }}",
                  "\t\t\t\t}",
                  "\t\t\t}",
                  "\t\t}",
                  "\t\tset_country_flag = ap_goal_done",
                  f'\t\tlog = "AP_GOAL {goal_country_tag}"',
                  "\t}"]
    lines += ["}", ""]
    return "\n".join(lines)

def unlock_effects_text(check_ids: List[str]) -> str:
    lines = ["# GENERATED by the client - do not edit by hand.", ""]
    for check_id in check_ids:
        lines += [f"ap_give_{check_id} = {{",
                  f"\tGER = {{",
                  f"\t\tset_country_flag = ap_unlock_{check_id}",
                  f"\t}}",
                  f'\tlog = "AP_UNLOCKED {check_id}"',
                  "}",
                  ""]
    lines += ["ap_filler_political_power = {",
              f"\tGER = {{",
              f"\t\tadd_political_power = {POLITICAL_POWER_PER_FILLER}",
              f"\t}}",
              '\tlog = "AP_FILLER political_power"',
              "}",
              ""]
    return "\n".join(lines)

def on_actions_text(starting_check_ids: List[str], goal_country_tag: Optional[str]) -> str:
    startup_unlock_lines = "".join(f"\t\t\t\tset_country_flag = ap_unlock_{check_id}\n" for check_id in starting_check_ids)
    weekly_unlock_lines = "".join(f"\t\t\t\t\tset_country_flag = ap_unlock_{check_id}\n" for check_id in starting_check_ids)
    daily_goal_text = ""
    if goal_country_tag:
        daily_goal_text = (
            "\ton_daily = {\n"
            "\t\teffect = {\n"
            "\t\t\tif = {\n"
            "\t\t\t\tlimit = {\n"
            "\t\t\t\t\toriginal_tag = GER\n"
            "\t\t\t\t\tNOT = { has_country_flag = ap_goal_war_seen }\n"
            f"\t\t\t\t\thas_war_with = {goal_country_tag}\n"
            "\t\t\t\t}\n"
            "\t\t\t\tset_country_flag = ap_goal_war_seen\n"
            "\t\t\t}\n"
            "\t\t}\n"
            "\t}\n"
        )
    return (
        "# GENERATED by the client - do not edit by hand.\n"
        "on_actions = {\n"
        "\ton_startup = {\n"
        "\t\teffect = {\n"
        "\t\t\tGER = {\n" + startup_unlock_lines +
        "\t\t\t}\n"
        "\t\t\tif = {\n"
        "\t\t\t\tlimit = {\n"
        "\t\t\t\t\tNOT = { has_global_flag = ap_start_logged }\n"
        f"\t\t\t\t\tGER = {{ has_country_flag = ap_unlock_{starting_check_ids[0]} }}\n"
        "\t\t\t\t}\n"
        "\t\t\t\tset_global_flag = ap_start_logged\n"
        f'\t\t\t\tlog = "AP_START {len(starting_check_ids)} start focuses unlocked"\n'
        "\t\t\t}\n"
        "\t\t}\n"
        "\t}\n"
        "\ton_weekly = {\n"
        "\t\teffect = {\n"
        "\t\t\tif = {\n"
        "\t\t\t\tlimit = { original_tag = GER }\n"
        "\t\t\t\tif = {\n"
        "\t\t\t\t\tlimit = { NOT = { has_country_flag = ap_start_unlocked } }\n"
        "\t\t\t\t\tset_country_flag = ap_start_unlocked\n" + weekly_unlock_lines +
        f'\t\t\t\t\tlog = "AP_START_WEEKLY {len(starting_check_ids)} start focuses unlocked"\n'
        "\t\t\t\t}\n"
        '\t\t\t\tlog = "AP_ALIVE"\n'
        "\t\t\t\tap_poll = yes\n"
        "\t\t\t}\n"
        "\t\t}\n"
        "\t}\n" + daily_goal_text +
        "}\n"
    )

DESCRIPTOR_TEXT = 'name="Archipelago HOI4"\npath="mod/%s"\nsupported_version="1.20.*"\n' % MOD_NAME

def write_text_file(path: str, text: str, with_byte_order_mark: bool = False) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    encoding = "utf-8-sig" if with_byte_order_mark else "utf-8"
    with open(path, "w", encoding=encoding, newline="\n") as file:
        file.write(text)

def build_mod(route: str, goal_country_tag: Optional[str], checks_module) -> BuildResult:
    tree_path = os.path.join(find_install_folder(), FOCUS_TREE_PATH)
    if not os.path.isfile(tree_path):
        raise FileNotFoundError(f"{tree_path} not found - is that the Hearts of Iron IV install folder?")
    if route not in checks_module.route_prerequisites:
        raise ValueError(f"unknown route {route!r}")

    focus_ids_of_check = {
        check_id: checks_module.checks[check_id].focus_ids
        for check_id in checks_module.route_prerequisites[route]
    }
    check_of_focus = {
        focus_id: check_id
        for check_id, focus_ids in focus_ids_of_check.items() for focus_id in focus_ids
    }

    with open(tree_path, encoding="utf-8-sig") as tree_file:
        gated_tree_text, gated_focus_count = add_unlock_gates(tree_file.read(), check_of_focus, route)

    mod_folder = os.path.join(find_user_folder(), "mod", MOD_NAME)
    write_text_file(os.path.join(mod_folder, FOCUS_TREE_PATH), gated_tree_text, with_byte_order_mark=True)
    effects_folder = os.path.join(mod_folder, "common", "scripted_effects")
    write_text_file(os.path.join(effects_folder, "ap_poll_effects.txt"), poll_effect_text(focus_ids_of_check, goal_country_tag))
    write_text_file(os.path.join(effects_folder, "ap_unlock_effects.txt"), unlock_effects_text(list(focus_ids_of_check)))
    write_text_file(os.path.join(mod_folder, "common", "on_actions", "ap_on_actions.txt"), on_actions_text(checks_module.starting_checks[route], goal_country_tag))
    write_text_file(os.path.join(mod_folder, "descriptor.mod"), DESCRIPTOR_TEXT)
    write_text_file(os.path.join(find_user_folder(), "mod", MOD_NAME + ".mod"), DESCRIPTOR_TEXT)
    manifest = {
        "builder_version": BUILDER_VERSION,
        "route": route,
        "goal_country_tag": goal_country_tag,
        "focus_tree_sha256": file_hash(tree_path)
    }
    write_text_file(os.path.join(mod_folder, "ap_manifest.json"), json.dumps(manifest, indent=4))
    return BuildResult(mod_folder, gated_focus_count, len(focus_ids_of_check))
