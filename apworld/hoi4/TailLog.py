import asyncio
import datetime
import os
import re
import subprocess
import sys
from typing import NamedTuple, Optional

AP_LOG_LINE = re.compile(r"\bAP_(CHECK|UNLOCKED|FILLER|GOAL)\s+(\S+)")

LOG_LINE_START = re.compile(r"^\[(\d\d):(\d\d):(\d\d)\]\[(\S+?)\]")
HEARTBEAT_STALE_SECONDS = 90

class LogEvent(NamedTuple):
    kind: str
    value: str

def parse_line(line: str) -> Optional[LogEvent]:
    """
    Parse a line and match it against the log pattern
    """
    start = LOG_LINE_START.match(line)
    if "AP_ALIVE" in line and start:
        # The value is the clock time the game wrote, so replaying an old log doesn't look like a live game
        return LogEvent(kind="ALIVE", value=":".join(start.groups()[:3]))
    if start and start.group(4) == "no_game_date":
        return LogEvent(kind="MENU", value="")
    match = AP_LOG_LINE.search(line)
    if match is None:
        return None
    return LogEvent(kind=match.group(1), value=match.group(2))

class GameActivity:
    """
    Whether a campaign is being played right now.
    """
    def __init__(self):
        self.in_menu = True
        self.last_heartbeat_seconds_of_day: Optional[int] = None

    def note(self, event: LogEvent) -> None:
        if event.kind == "ALIVE":
            hours, minutes, seconds = (int(part) for part in event.value.split(":"))
            self.last_heartbeat_seconds_of_day = hours * 3600 + minutes * 60 + seconds
            self.in_menu = False
        elif event.kind == "MENU":
            self.in_menu = True

    def campaign_is_running(self, now: Optional[datetime.datetime] = None) -> bool:
        if self.in_menu or self.last_heartbeat_seconds_of_day is None:
            return False
        now = now or datetime.datetime.now()
        now_seconds_of_day = now.hour * 3600 + now.minute * 60 + now.second
        return (now_seconds_of_day - self.last_heartbeat_seconds_of_day) % 86400 <= HEARTBEAT_STALE_SECONDS

def game_is_running() -> bool:
    if sys.platform != "win32":
        return False
    try:
        tasks = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq hoi4.exe", "/NH"],
            capture_output=True, text=True, timeout=10, creationflags=subprocess.CREATE_NO_WINDOW
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return "hoi4.exe" in tasks.stdout.lower()

def find_game_log(user_folder: str) -> str:
    return os.path.join(user_folder, "logs", "game.log")

async def tail_log(
    log_path: str,
    event_queue: "asyncio.Queue[LogEvent]",
    poll_interval: float = 0.5,
    skip_existing: bool = False
) -> None:
    """
    Read the log file for AP_* events, and report them until cancelled
    """
    read_position = 0
    if skip_existing:
        try:
            read_position = os.path.getsize(log_path)
        except OSError:
            pass
    unfinished_line = ""
    while True:
        try:
            file_size = os.path.getsize(log_path)
        except OSError:
            file_size = None
        if file_size is None:
            read_position, unfinished_line = 0, ""
        else:
            if file_size < read_position:
                read_position, unfinished_line = 0, ""
            if file_size > read_position:
                try:
                    with open(log_path, "rb") as log_file:
                        log_file.seek(read_position)
                        new_bytes = log_file.read(file_size - read_position)
                except OSError:
                    new_bytes = b""
                read_position += len(new_bytes)

                text = unfinished_line + new_bytes.decode("utf-8", errors="replace")
                *complete_lines, unfinished_line = text.split("\n")
                for line in complete_lines:
                    event = parse_line(line)
                    if event is not None:
                        await event_queue.put(event)
        await asyncio.sleep(poll_interval)