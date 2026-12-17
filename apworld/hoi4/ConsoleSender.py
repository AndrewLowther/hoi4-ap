"""
Send the received items to HOI4 via console commands

We have to find the game window and run the commands within it
and they are intentionally limited to effect ap_* events
so we don't send anything unintentionally spooky
"""

import asyncio
import collections
import ctypes
import json
import logging
import os
import re
import sys
from typing import Callable, Dict, List, NamedTuple, Optional

# Limit to only things starting with "ap_" or we might break the game
# It shouldn't, as testing just returned an "undefined effect" or similar
ALLOWED_RUN_COMMAND = re.compile(r"^run [A-Za-z0-9_]+\.txt$")
ALLOWED_COMMAND = re.compile(r"^effect (ap_give_[A-Za-z0-9_]+|ap_filler_political_power)$")

# The game window title also contains the graphics API
# In my windows case it's DirectX 11, we'll find out if that's
# going to cause a problem - It doesn't YIPPEE
GAME_WINDOW_TITLE = "Hearts of Iron IV"
CONFIRMATION_TIMEOUT_SECONDS = 5.0
UNLOCK_ATTEMPTS = 3
MAX_ITEMS_PER_FILE = 40
SECONDS_PER_ITEM_IN_FILE = 0.25
COMMAND_FILE_NAME = "ap_deliver.txt"
FILLER_ATTEMPTS = 1
WAIT_FOR_GAME_WINDOW_SECONDS = 1.0
# Reasonable times for waiting? Tested on my hardware which is
# relatively old, but needs testing on other setups
IDLE_SECONDS_BEFORE_TYPING = 2.0
SECONDS_BETWEEN_KEYS = 0.005
SECONDS_AFTER_CONSOLE_TOGGLE = 0.15

# Keyboard scancodes, US only at the minute as we don't need
# any specific keybinds like quotes or the @ symbol which differ
# This is also a QWERTY layout, we'll probably need some check
# to see if the keyboard is DVORAK, or ISO EU layout
CONSOLE_KEY = 0x29
ENTER_KEY = 0x1C
SHIFT_KEY = 0x2A
SPACE_KEY = 0x39
MINUS_KEY = 0x0C
PERIOD_KEY = 0x34
LETTER_SCANCODES = dict(zip("qwertyuiop", range(0x10, 0x1A)))
LETTER_SCANCODES.update(zip("asdfghjkl", range(0x1E, 0x27)))
LETTER_SCANCODES.update(zip("zxcvbnm", range(0x2C, 0x33)))
DIGIT_SCANCODES = dict(zip("1234567890", range(0x02, 0x0C)))
KEY_EVENT_SCANCODE = 0x0008
KEY_EVENT_KEY_UP = 0x0002
INPUT_KEYBOARD = 1

class KeyPress(NamedTuple):
    scancode: int
    with_shift: bool = False

def key_presses_for_text(text: str) -> List[KeyPress]:
    """
    Key presses for text inputs
    """
    key_presses = []
    for character in text:
        if character == " ":
            key_presses.append(KeyPress(SPACE_KEY))
        elif character == ".":
            key_presses.append(KeyPress(PERIOD_KEY))
        elif character == "_":
            key_presses.append(KeyPress(MINUS_KEY, with_shift=True))  # shift + minus
        elif character.lower() in LETTER_SCANCODES:
            key_presses.append(KeyPress(LETTER_SCANCODES[character.lower()], with_shift=character.isupper()))
        elif character in DIGIT_SCANCODES:
            key_presses.append(KeyPress(DIGIT_SCANCODES[character]))
        else:
            raise ValueError(f"Can't type {character!r} into the console")
    return key_presses

class MouseInput(ctypes.Structure):
    # Never used, but we need INPUT size to match the largest member of the union
    _fields_ = [
        ("dx", ctypes.c_int32),
        ("dy", ctypes.c_int32),
        ("mouse_data", ctypes.c_uint32),
        ("flags", ctypes.c_uint32),
        ("time", ctypes.c_uint32),
        ("extra_info", ctypes.c_size_t)
    ]

class KeyboardInput(ctypes.Structure):
    _fields_ = [
        ("virtual_key", ctypes.c_ushort),
        ("scancode", ctypes.c_ushort),
        ("flags", ctypes.c_uint32),
        ("time", ctypes.c_uint32),
        ("extra_info", ctypes.c_size_t)
    ]

class InputUnion(ctypes.Union):
    _fields_ = [("mouse", MouseInput), ("keyboard", KeyboardInput)]

class Input(ctypes.Structure):
    _fields_ = [("type", ctypes.c_uint32), ("union", InputUnion)]

def make_key_event(scancode: int, key_up: bool) -> Input:
    flags = KEY_EVENT_SCANCODE | (KEY_EVENT_KEY_UP if key_up else 0)
    return Input(type=INPUT_KEYBOARD, union=InputUnion(keyboard=KeyboardInput(0, scancode, flags, 0, 0)))

def game_window_is_focused() -> bool:
    """
    Keystrokes go to whatever window has focus, so make sure the game is the one
    """
    if sys.platform != "win32":
        return False
    window = ctypes.windll.user32.GetForegroundWindow()
    title_buffer = ctypes.create_unicode_buffer(256)
    ctypes.windll.user32.GetWindowTextW(window, title_buffer, len(title_buffer))
    return GAME_WINDOW_TITLE in title_buffer.value

class LastInputInfo(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("tick", ctypes.c_uint32)]

def last_input_tick() -> int:
    if sys.platform != "win32":
        return 0
    last_input = LastInputInfo(size=ctypes.sizeof(LastInputInfo))
    ctypes.windll.user32.GetLastInputInfo(ctypes.byref(last_input))
    return last_input.tick

def seconds_since_input() -> float:
    if sys.platform != "win32":
        return 0.0
    return ((ctypes.windll.kernel32.GetTickCount() - last_input_tick()) & 0xFFFFFFFF) / 1000

async def press_keys(key_presses: List[KeyPress]) -> None:
    """
    Send the key presses to the focused window with SendInput (Windows only).
    """
    for key_press in key_presses:
        if key_press.with_shift:
            ctypes.windll.user32.SendInput(1, ctypes.byref(make_key_event(SHIFT_KEY, key_up=False)), ctypes.sizeof(Input))
        for key_up in (False, True):
            ctypes.windll.user32.SendInput(1, ctypes.byref(make_key_event(key_press.scancode, key_up)), ctypes.sizeof(Input))
            await asyncio.sleep(SECONDS_BETWEEN_KEYS)
        if key_press.with_shift:
            ctypes.windll.user32.SendInput(1, ctypes.byref(make_key_event(SHIFT_KEY, key_up=True)), ctypes.sizeof(Input))

class DeliveryState:
    """
    How many received items have been delivered. Saved to disk.
    """
    def __init__(self, path: str):
        self.path = path
        self.delivered_item_count = 0
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as state_file:
                self.delivered_item_count = json.load(state_file).get("delivered_item_count", 0)

    def save(self) -> None:
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(self.path, "w", encoding="utf-8") as state_file:
            json.dump({"delivered_item_count": self.delivered_item_count}, state_file, indent=4)

class PlayerInterfered(Exception):
    """
    The player touched the keyboard or mouse while the client was typing.
    """

class ConsoleSender:
    def __init__(
        self,
        check_id_of_item_code: Dict[int, str],
        filler_item_code: int,
        state: DeliveryState,
        is_game_focused: Callable[[], bool] = game_window_is_focused,
        send_key_presses: Callable[[List[KeyPress]], "asyncio.Future"] = press_keys,
        seconds_idle: Callable[[], float] = seconds_since_input,
        read_input_tick: Callable[[], int] = last_input_tick,
        is_game_active: Callable[[], bool] = lambda: True,
        command_file_folder: str = "."
    ):
        self.check_id_of_item_code = check_id_of_item_code
        self.filler_item_code = filler_item_code
        self.state = state
        self.is_game_focused = is_game_focused
        self.send_key_presses = send_key_presses
        self.confirmations: "asyncio.Queue[str]" = asyncio.Queue()
        self.replay_until_item_count = 0
        self.has_new_items = asyncio.Event()
        self.seconds_idle = seconds_idle
        self.read_input_tick = read_input_tick
        self.is_game_active = is_game_active
        self.command_file_folder = command_file_folder
        self.failed_attempts = 0
        self.input_tick_after_ours: Optional[int] = None

    def command_for_item(self, item_code: int) -> Optional[str]:
        if item_code == self.filler_item_code:
            return "effect ap_filler_political_power"
        check_id = self.check_id_of_item_code.get(item_code)
        return f"effect ap_give_{check_id}" if check_id else None

    def note_log_event(self, kind: str, value: str) -> None:
        """
        Called for every item line the game logs.
        """
        self.confirmations.put_nowait(f"{kind} {value}")

    def expected_confirmation(self, item_code: int) -> str:
        if item_code == self.filler_item_code:
            return "FILLER political_power"
        return f"UNLOCKED {self.check_id_of_item_code[item_code]}"

    async def send(self, key_presses: List[KeyPress]) -> None:
        """
        Type the key presses one at a time.
        """
        for key_press in key_presses:
            if self.input_tick_after_ours is not None and self.read_input_tick() != self.input_tick_after_ours:
                raise PlayerInterfered()
            await self.send_key_presses([key_press])
            self.input_tick_after_ours = self.read_input_tick()

    def commands_for_batch(self, item_codes: List[int], first_index: int) -> List[Optional[str]]:
        """
        One entry per item, starting at first_index: its command, or None if there's nothing to type for it.
        A resync repeats unlocks but not filler, and items from other games have no command.
        """
        commands = []
        for offset, item_code in enumerate(item_codes):
            replaying = first_index + offset < self.replay_until_item_count
            if replaying and item_code == self.filler_item_code:
                commands.append(None)
            else:
                commands.append(self.command_for_item(item_code))
        return commands

    def write_command_file(self, commands: List[str]) -> None:
        for command in commands:
            if not ALLOWED_COMMAND.match(command):
                raise ValueError(f"Refusing to put {command!r} in the command file")
        os.makedirs(self.command_file_folder, exist_ok=True)
        with open(os.path.join(self.command_file_folder, COMMAND_FILE_NAME), "w", encoding="utf-8") as command_file:
            command_file.write("\n".join(commands) + "\n")

    async def run_batch(self, item_codes: List[int], commands: List[Optional[str]]) -> List[bool]:
        """
        Write the commands to a file and have the game run it with one typed command.
        Returns, for each item, whether it is done: True for items with nothing to type, and for the others
        whether the game confirmed it in its log.
        """
        to_type = [command for command in commands if command is not None]
        expected = [
            self.expected_confirmation(item_code)
            for item_code, command in zip(item_codes, commands) if command is not None
        ]
        self.write_command_file(to_type)
        while not self.confirmations.empty():
            self.confirmations.get_nowait()  # a confirmation left over from earlier isn't from this file
        run_command = f"run {COMMAND_FILE_NAME}"
        if not ALLOWED_RUN_COMMAND.match(run_command):
            raise ValueError(f"Refusing to type {run_command!r}")
        await self.send(key_presses_for_text(run_command) + [KeyPress(ENTER_KEY)])

        wanted = collections.Counter(expected)
        seen: collections.Counter = collections.Counter()
        try:
            async with asyncio.timeout(CONFIRMATION_TIMEOUT_SECONDS + SECONDS_PER_ITEM_IN_FILE * len(to_type)):
                while any(seen[confirmation] < count for confirmation, count in wanted.items()):
                    seen[await self.confirmations.get()] += 1
        except TimeoutError:
            pass

        used: collections.Counter = collections.Counter()
        done = []
        for item_code, command in zip(item_codes, commands):
            if command is None:
                done.append(True)
                continue
            confirmation = self.expected_confirmation(item_code)
            used[confirmation] += 1
            done.append(used[confirmation] <= seen[confirmation])
        return done

    async def wait_until_player_is_idle(self) -> None:
        told_player = False
        while not (self.is_game_active() and self.is_game_focused() and self.seconds_idle() >= IDLE_SECONDS_BEFORE_TYPING):
            if not told_player:
                logging.info(
                    "Items are waiting. Load into a game with the Archipelago mod and leave it running (not paused), "
                    "click the Hearts of Iron IV window, then leave the keyboard and mouse alone for a moment."
                )
                told_player = True
            await asyncio.sleep(WAIT_FOR_GAME_WINDOW_SECONDS)
        self.input_tick_after_ours = None

    async def deliver_pending(self, received_item_codes: List[int]) -> bool:
        """
        Open the console once, deliver the waiting items through a command file, then close it.
        If the player touches anything part way through, stop, put the console away and return True to say try again.
        """
        await self.wait_until_player_is_idle()
        await self.send([KeyPress(CONSOLE_KEY)])
        await asyncio.sleep(SECONDS_AFTER_CONSOLE_TOGGLE)
        try:
            while self.state.delivered_item_count < len(received_item_codes):
                if not self.is_game_active():
                    logging.info("The game stopped running, pausing item delivery.")
                    return True
                first_index = self.state.delivered_item_count
                batch_codes = received_item_codes[first_index:first_index + MAX_ITEMS_PER_FILE]
                commands = self.commands_for_batch(batch_codes, first_index)
                if all(command is None for command in commands):
                    done = [True] * len(batch_codes)
                else:
                    done = await self.run_batch(batch_codes, commands)

                for item_code, item_done in zip(batch_codes, done):
                    if not item_done:
                        break
                    self.state.delivered_item_count += 1
                self.state.save()

                if all(done):
                    self.failed_attempts = 0
                    continue
                stuck_item = received_item_codes[self.state.delivered_item_count]
                if stuck_item == self.filler_item_code:
                    logging.warning("Skipping a filler item the game never confirmed.")
                    self.state.delivered_item_count += 1
                    self.state.save()
                    continue
                self.failed_attempts += 1
                logging.warning(
                    "No confirmation from the game for '%s' (attempt %d of %d).",
                    self.command_for_item(stuck_item), self.failed_attempts, UNLOCK_ATTEMPTS
                )
                if self.failed_attempts >= UNLOCK_ATTEMPTS:
                    self.failed_attempts = 0
                    logging.warning("Giving up on an item for now; use /resync once the game is running the mod.")
                    await self.send([KeyPress(CONSOLE_KEY)])
                    return False
        except PlayerInterfered:
            logging.info("Input detected, pausing item delivery until you stop.")
            await self.wait_until_player_is_idle()
            await self.send([KeyPress(CONSOLE_KEY)])
            await asyncio.sleep(SECONDS_AFTER_CONSOLE_TOGGLE)
            return True
        await asyncio.sleep(SECONDS_AFTER_CONSOLE_TOGGLE)
        await self.send([KeyPress(CONSOLE_KEY)])
        return False

    def resync(self, received_item_count: int) -> None:
        """
        Deliver all the old items again, in case we crash or start a new game
        you're not stuck
        """
        self.replay_until_item_count = received_item_count
        self.state.delivered_item_count = 0
        self.state.save()
        self.has_new_items.set()

    async def deliver_in_order(self, received_item_codes: Callable[[], List[int]]) -> None:
        """
        Deliver each received item in order.
        """
        while True:
            item_codes = received_item_codes()
            if self.state.delivered_item_count < len(item_codes):
                if await self.deliver_pending(item_codes):
                    continue
            self.has_new_items.clear()
            await self.has_new_items.wait()
