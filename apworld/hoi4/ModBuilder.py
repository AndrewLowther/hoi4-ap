"""
Build the Hearts of Iron IV mod for one route, from the player's own game files.

Nothing from the vanilla tree is shipped: the gated copy of common/national_focus/germany.txt is written here, on the
player's machine, from the file in their own install. Only the standard library is used.

    build_mod(install_folder, user_folder, route, checks_module)  -> BuildResult
    needs_rebuild(install_folder, user_folder, route)             -> bool  (route or the game's germany.txt changed)

`checks_module` is the world's Checks module (CHECKS, ROUTE_PREREQUISITES).
`user_folder` is Documents/Paradox Interactive/Hearts of Iron IV.
"""
import hashlib
import json
import os
import re
from typing import Dict, List, NamedTuple, Optional, Tuple

BUILDER_VERSION = 1
MOD_NAME = "ap_hoi4"
POLITICAL_POWER_PER_FILLER = 50
FOCUS_TREE_PATH = os.path.join("common", "national_focus", "germany.txt")

LIKELY_INSTALL_FOLDERS = [
    r"C:\Program Files (x86)\Steam\steamapps\common\Hearts of Iron IV",
    r"C:\Program Files\Steam\steamapps\common\Hearts of Iron IV",
    os.path.expanduser("~/.steam/steam/steamapps/common/Hearts of Iron IV"),
    os.path.expanduser("~/Library/Application Support/Steam/steamapps/common/Hearts of Iron IV"),
]
LIKELY_USER_FOLDERS = [
    os.path.join("~", "Documents", "Paradox Interactive", "Hearts of Iron IV"),
    os.path.join("~", "OneDrive", "Documents", "Paradox Interactive", "Hearts of Iron IV"),
    os.path.join("~", ".local", "share", "Paradox Interactive", "Hearts of Iron IV"),
]

FOCUS_BLOCK_START = re.compile(r"(?<![\w])focus\s*=\s*\{")
FOCUS_ID_CHARACTERS = re.compile(r"[\w@]+")

class BuildResult(NamedTuple):
    mod_folder: str
    gated_focus_count: int
    check_count: int

def find_install_folder() -> Optional[str]:
    for folder in LIKELY_INSTALL_FOLDERS:
        if os.path.isfile(os.path.join(folder, FOCUS_TREE_PATH)):
            return folder
    return None

def find_user_folder() -> Optional[str]:
    for folder in LIKELY_USER_FOLDERS:
        folder = os.path.expanduser(folder)
        if os.path.isdir(folder):
            return folder
    return None

def file_hash(path: str) -> str:
    with open(path, "rb") as file:
        return hashlib.sha256(file.read()).hexdigest()

def needs_rebuild(install_folder: str, user_folder: str, route: str) -> bool:
    manifest_path = os.path.join(user_folder, "mod", MOD_NAME, "ap_manifest.json")
    try:
        with open(manifest_path) as manifest_file:
            manifest = json.load(manifest_file)
    except (OSError, ValueError):
        return True
    return (manifest.get("builder_version") != BUILDER_VERSION
            or manifest.get("route") != route
            or manifest.get("focus_tree_sha256") != file_hash(os.path.join(install_folder, FOCUS_TREE_PATH)))

# ---- reading and gating the focus tree ---------------------------------------------------------------------------

def find_closing_brace(text: str, opening_brace_index: int) -> int:
    """Index of the '}' matching the '{' at opening_brace_index, skipping comments and quoted strings."""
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
    """For each `key =` directly inside text[start:end] (not in nested braces): (index of key, index just after `=`)."""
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

def add_unlock_gates(tree_text: str, check_of_focus: Dict[str, str]) -> Tuple[str, int]:
    """Add `has_country_flag = ap_unlock_<check>` to the `available` block of every focus in check_of_focus."""
    insertions = []  # (index in tree_text, text to insert)
    gated_focus_ids = set()
    for match in FOCUS_BLOCK_START.finditer(tree_text):
        line_start = tree_text.rfind("\n", 0, match.start()) + 1
        if "#" in tree_text[line_start:match.start()]:
            continue  # this "focus = {" is inside a comment
        block_start = match.end() - 1
        block_end = find_closing_brace(tree_text, block_start)
        id_keys = find_top_level_keys(tree_text, block_start + 1, block_end, "id")
        if not id_keys:
            continue
        focus_id = FOCUS_ID_CHARACTERS.match(tree_text, id_keys[0][1]).group(0)
        if focus_id not in check_of_focus:
            continue
        condition = f"has_country_flag = ap_unlock_{check_of_focus[focus_id]}"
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

def poll_effect_text(focus_ids_of_check: Dict[str, List[str]]) -> str:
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
    lines += ["}", ""]
    return "\n".join(lines)

def unlock_effects_text(check_ids: List[str]) -> str:
    lines = ["# GENERATED by the client - do not edit by hand.", ""]
    for check_id in check_ids:
        lines += [f"ap_give_{check_id} = {{",
                  f"\tset_country_flag = ap_unlock_{check_id}",
                  f'\tlog = "AP_UNLOCKED {check_id}"',
                  "}",
                  ""]
    lines += ["ap_filler_political_power = {",
              f"\tadd_political_power = {POLITICAL_POWER_PER_FILLER}",
              '\tlog = "AP_FILLER political_power"',
              "}",
              ""]
    return "\n".join(lines)

ON_ACTIONS_TEXT = """# GENERATED by the client - do not edit by hand.
on_actions = {
	on_weekly = {
		effect = {
			if = {
				limit = { original_tag = GER }
				ap_poll = yes
			}
		}
	}
}
"""

DESCRIPTOR_TEXT = 'name="Archipelago HOI4"\npath="mod/%s"\nsupported_version="1.20.*"\n' % MOD_NAME

def write_text_file(path: str, text: str, with_byte_order_mark: bool = False) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    encoding = "utf-8-sig" if with_byte_order_mark else "utf-8"
    with open(path, "w", encoding=encoding, newline="\n") as file:
        file.write(text)

def build_mod(install_folder: str, user_folder: str, route: str, checks_module) -> BuildResult:
    tree_path = os.path.join(install_folder, FOCUS_TREE_PATH)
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
        gated_tree_text, gated_focus_count = add_unlock_gates(tree_file.read(), check_of_focus)

    mod_folder = os.path.join(user_folder, "mod", MOD_NAME)
    write_text_file(os.path.join(mod_folder, FOCUS_TREE_PATH), gated_tree_text, with_byte_order_mark=True)
    effects_folder = os.path.join(mod_folder, "common", "scripted_effects")
    write_text_file(os.path.join(effects_folder, "ap_poll_effects.txt"), poll_effect_text(focus_ids_of_check))
    write_text_file(os.path.join(effects_folder, "ap_unlock_effects.txt"), unlock_effects_text(list(focus_ids_of_check)))
    write_text_file(os.path.join(mod_folder, "common", "on_actions", "ap_on_actions.txt"), ON_ACTIONS_TEXT)
    write_text_file(os.path.join(mod_folder, "descriptor.mod"), DESCRIPTOR_TEXT)
    write_text_file(os.path.join(user_folder, "mod", MOD_NAME + ".mod"), DESCRIPTOR_TEXT)
    manifest = {
        "builder_version": BUILDER_VERSION,
        "route": route,
        "focus_tree_sha256": file_hash(tree_path)
    }
    write_text_file(os.path.join(mod_folder, "ap_manifest.json"), json.dumps(manifest, indent=4))
    return BuildResult(mod_folder, gated_focus_count, len(focus_ids_of_check))
