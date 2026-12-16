"""
Look up the in-game display name of every focus.

Usage: names.py <folder with the *focus_l_english.yml files> [foci.json] [output names.json]

The *focus_l_english.yml files can be found within the game's localisation folder,
on windows that's typically:
C:\Program Files (x86)\Steam\steamapps\common\Hearts of Iron IV\localisation\{language}
In this mod's case, the chosen language is English
"""
import collections
import glob
import json
import os
import re
import sys

LOCALISATION_LINE = re.compile(r'^\s*([A-Za-z0-9_.]+):\d*\s+"(.*?)"\s*(?:#.*)?$', re.MULTILINE)

def load_localisation(folder):
    display_text = {}
    for path in sorted(glob.glob(os.path.join(folder, "*focus_l_english.yml"))):
        with open(path, encoding="utf-8-sig") as localisation_file:
            entries = LOCALISATION_LINE.findall(localisation_file.read())
        for key, text in entries:
            display_text[key] = text
        print(f"{os.path.basename(path)}: {len(entries)} entries")
    return display_text

def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    foci_path = sys.argv[2] if len(sys.argv) > 2 else "foci.json"
    output_path = sys.argv[3] if len(sys.argv) > 3 else "names.json"
    display_text = load_localisation(sys.argv[1])
    with open(foci_path) as foci_file:
        focus_ids = [focus["focus_id"] for focus in json.load(foci_file)]
    display_names = {focus_id: display_text.get(focus_id) for focus_id in focus_ids}
    with open(output_path, "w", encoding="utf-8") as output_file:
        json.dump(display_names, output_file, indent=4, ensure_ascii=False)
    unnamed = [focus_id for focus_id, name in display_names.items() if name is None]
    name_counts = collections.Counter(name for name in display_names.values() if name)
    repeated = sorted(name for name, count in name_counts.items() if count > 1)
    print(f"{len(focus_ids)} focuses, {len(unnamed)} without a name: {unnamed}")
    print(f"display names used by more than one focus: {repeated}")

if __name__ == "__main__":
    main()
