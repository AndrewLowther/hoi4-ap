"""
Read the Germany focus tree into a JSON table.

Usage: parse.py <germany.txt> [output.json]

Each focus becomes one entry: its id, prerequisite groups, mutually exclusive focuses, cost,
map position, required DLCs and whether it has a bypass block.
"""
import json
import re
import sys

WORD_CHARACTER = re.compile(r"\w")
IDENTIFIER = re.compile(r"[A-Za-z_0-9]+")
FOCUS_BLOCK_START = re.compile(r"(?<![\w])focus\s*=\s*\{")
DLC_REFERENCE = re.compile(r'has_dlc\s*=\s*"([^"]+)"')

def remove_comments(text):
    return re.sub(r"#[^\n]*", "", text)

def find_closing_brace(text, opening_brace_index):
    """
    Index of the '}' that closes the '{' at opening_brace_index.
    """
    depth = 0
    for index in range(opening_brace_index, len(text)):
        if text[index] == "{":
            depth += 1
        elif text[index] == "}":
            depth -= 1
            if depth == 0:
                return index
    raise ValueError("unbalanced braces in the focus tree")

def read_top_level_entries(block_text, key):
    """
    Values of `key = ...` found directly inside block_text, not inside nested braces.

    A braced value is returned as the text between its braces; any other value as a string.
    """
    entries = []
    depth = 0
    index = 0
    key_pattern = re.compile(key + r"\s*=\s*")
    while index < len(block_text):
        character = block_text[index]
        if character == "{":
            depth += 1
        elif character == "}":
            depth -= 1
        elif depth == 0:
            match = key_pattern.match(block_text, index)
            follows_word_character = index > 0 and WORD_CHARACTER.match(block_text[index - 1])
            if match and not follows_word_character:
                value_start = match.end()
                if block_text[value_start] == "{":
                    value_end = find_closing_brace(block_text, value_start)
                    entries.append(block_text[value_start + 1:value_end])
                    index = value_end
                else:
                    entries.append(re.match(r"[^\s}]+", block_text[value_start:]).group(0))
        index += 1
    return entries

def focus_names_in(block_text):
    return [name for name in IDENTIFIER.findall(block_text) if name != "focus"]

def first_or_none(values):
    return values[0] if values else None

def parse_focus(block_text):
    focus_ids = read_top_level_entries(block_text, "id")
    if not focus_ids:
        return None
    dlc_blocks = (
        read_top_level_entries(block_text, "available")
        + read_top_level_entries(block_text, "allow_branch")
        + read_top_level_entries(block_text, "will_lead_to_war_with")
    )
    return {
        "focus_id": focus_ids[0],
        "prerequisite_groups": [focus_names_in(group) for group in read_top_level_entries(block_text, "prerequisite")],
        "mutually_exclusive": [
            name for group in read_top_level_entries(block_text, "mutually_exclusive")
            for name in focus_names_in(group)
        ],
        "cost": first_or_none(read_top_level_entries(block_text, "cost")),
        "required_dlcs": sorted(set(DLC_REFERENCE.findall("".join(dlc_blocks)))),
        "has_bypass": bool(read_top_level_entries(block_text, "bypass")),
        "x": first_or_none(read_top_level_entries(block_text, "x")),
        "y": first_or_none(read_top_level_entries(block_text, "y")),
        "relative_position_id": first_or_none(read_top_level_entries(block_text, "relative_position_id")),
        "icon": first_or_none(read_top_level_entries(block_text, "icon")),
    }

def parse_focus_tree(tree_text):
    tree_text = remove_comments(tree_text)
    focuses = []
    for match in FOCUS_BLOCK_START.finditer(tree_text):
        opening_brace = match.end() - 1
        closing_brace = find_closing_brace(tree_text, opening_brace)
        focus = parse_focus(tree_text[opening_brace + 1:closing_brace])
        if focus:
            focuses.append(focus)
    return focuses

def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    output_path = sys.argv[2] if len(sys.argv) > 2 else "foci.json"
    with open(sys.argv[1], encoding="utf-8-sig") as tree_file:
        focuses = parse_focus_tree(tree_file.read())
    with open(output_path, "w") as output_file:
        json.dump(focuses, output_file, indent=4)
    focus_ids = [focus["focus_id"] for focus in focuses]
    print(f"{len(focus_ids)} focuses ({len(set(focus_ids))} unique) -> {output_path}")

if __name__ == "__main__":
    main()