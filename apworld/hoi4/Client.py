import logging
import asyncio
from typing import Optional

from CommonClient import ClientCommandProcessor, CommonContext, get_base_parser, gui_enabled, server_loop
from NetUtils import ClientStatus
from Utils import user_path
from .Items import FILLER_ITEM_ID
from .TailLog import GameActivity, LogEvent, find_game_log, game_is_running, tail_log
from .ConsoleSender import ConsoleSender, DeliveryState
from . import Checks_GER

from .ModBuilder import build_mod, find_install_folder, find_user_folder, needs_rebuild

class Hoi4CommandProcessor(ClientCommandProcessor):
    def _cmd_resync(self):
        """
        Give every unlock to the game again, for a new game or an older save.
        """
        if self.ctx.console_sender is None:
            logging.info("Not connected yet.")
            return
        self.ctx.console_sender.resync(len(self.ctx.items_received))
        logging.info("Delivering all %d items again.", len(self.ctx.items_received))

class HOI4Context(CommonContext):

    game = "Hearts of Iron IV"
    items_handling = 0b111
    want_slot_data = True
    command_processor = Hoi4CommandProcessor

    def __init__(self, address, password):
        super().__init__(address, password)
        self.background: set[asyncio.Task] = set()
        self.log_tasks: list[asyncio.Task] = []
        self.console_sender: ConsoleSender | None = None
        self.route = "fascist"
        self.game_activity = GameActivity()
        self.goal = "conquer_country"
        self.goal_country_tag: Optional[str] = None
        self.goal_sent = False

    async def server_auth(self, password_requested: bool = False):
        if password_requested and not self.password:
            await super().server_auth(password_requested)
        await self.get_username()
        await self.send_connect()

    def on_package(self, cmd: str, args: dict):
        if cmd == "ReceivedItems" and self.console_sender is not None:
            self.console_sender.has_new_items.set()
        if cmd == "Connected":
            if self.server_seed_name is None:
                logging.warning("Server seed name is not set")
                return

            logging.info("Received the args: %s", args)
            logging.info("Connected to server as slot: %s", self.slot)

            slot_data = args.get("slot_data", {})
            self.route = slot_data.get("route", "fascist")
            self.goal = slot_data.get("goal", "conquer_country")
            self.goal_country_tag = slot_data.get("goal_country_tag")
            self.goal_sent = False
            logging.info("Route set to: %s", self.route)
            logging.info("Goal: %s", f"conquer {self.goal_country_tag}" if self.goal_country_tag else "complete the focus tree")
            logging.info("Slot data: %s", slot_data)

            install, user = find_install_folder(), find_user_folder()
            if not install:
                logging.error("Could not find the Hearts of Iron IV install folder.")
                return

            if not user:
                logging.error("Could not find the Hearts of Iron IV user folder (usually Documents/Paradox Interactive).")
                return

            if needs_rebuild(self.route, self.goal_country_tag):
                try:
                    result = build_mod(self.route, self.goal_country_tag, Checks_GER)
                except (OSError, ValueError) as error:
                    logging.error("Could not build the mod: %s", error)
                    return
                logging.info(
                    "Built the mod: %d checks, %d gated focuses. Restart Hearts of Iron IV, "
                    + "then enable 'Archipelago HOI4' in the launcher.",
                    result.check_count,
                    result.gated_focus_count
                )

            self.start_tailing_log(user)

    def start_tailing_log(self, user_folder: str):
        """
        Open the game.log file and follow it
        """
        for old_task in self.log_tasks:
            old_task.cancel()
        log_path = find_game_log(user_folder)
        event_queue: asyncio.Queue[LogEvent] = asyncio.Queue()
        state_path = user_path("hoi4", f"delivery_{self.server_seed_name}_{self.slot}.json")
        self.console_sender = ConsoleSender(
            check_id_of_item_code={check.code: check_id for check_id, check in Checks_GER.checks.items()},
            filler_item_code=FILLER_ITEM_ID,
            state=DeliveryState(state_path),
            is_game_active=self.game_activity.campaign_is_running,
            command_file_folder=user_folder,
        )
        game_running = game_is_running()
        logging.info(
            "Watching %s for completed events%s.", log_path,
            "" if game_running else " (the game isn't running, so ignoring the last session's log)"
        )
        self.log_tasks = [
            self.spawn_task(tail_log(log_path, event_queue, skip_existing=not game_running), name="log tailer"),
            self.spawn_task(self.handle_log_events(event_queue), name="log events"),
            self.spawn_task(
                self.console_sender.deliver_in_order(lambda: [item.item for item in self.items_received]),
                name="item delivery",
            ),
        ]
        self.console_sender.has_new_items.set()

    async def handle_log_events(self, event_queue: "asyncio.Queue[LogEvent]"):
        while True:
            event = await event_queue.get()
            self.game_activity.note(event)
            if event.kind == "CHECK":
                check = Checks_GER.checks.get(event.value)
                if check is None:
                    logging.warning("Unknown check: %s", event.value)
                    continue

                if check.code not in self.checked_locations:
                    logging.info("Completed: %s", check.display_name)
                    await self.check_locations([check.code])
                await self.send_goal_if_focus_tree_complete()
            elif event.kind in ("UNLOCKED", "FILLER"):
                self.console_sender.note_log_event(event.kind, event.value)
            elif event.kind == "GOAL":
                logging.info("Goal complete: %s has been conquered.", event.value)
                await self.send_goal()

    async def send_goal(self):
        if not self.goal_sent:
            self.goal_sent = True
            await self.send_msgs([
                {
                    "cmd": "StatusUpdate",
                    "status": ClientStatus.CLIENT_GOAL
                }
            ])

    async def send_goal_if_focus_tree_complete(self):
        if self.goal != "complete_focus_tree":
            return
        route_codes = {Checks_GER.checks[check_id].code for check_id in Checks_GER.route_prerequisites[self.route]}
        if route_codes <= set(self.locations_checked):
            logging.info("Goal complete: every focus on the route has been completed.")
            await self.send_goal()

    def spawn_task(self, coro, name: str = None):
        task = asyncio.create_task(coro, name=name)
        self.background.add(task)
        task.add_done_callback(self.background.discard)
        task.add_done_callback(self.report_task_failure)
        return task

    @staticmethod
    def report_task_failure(task: asyncio.Task):
        if not task.cancelled() and task.exception() is not None:
            logging.error("Background task '%s' failed: %r", task.get_name(), task.exception())

def main():
    parser = get_base_parser(description="Hearts of Iron IV client")
    parser.add_argument("--name", default=None, help="Slot name to connect as.")
    args = parser.parse_args()
    logging.getLogger().setLevel(logging.INFO)

    async def run():
        ctx = HOI4Context(args.connect, args.password)
        ctx.auth = args.name
        ctx.server_task = ctx.spawn_task(server_loop(ctx), name="server loop")
        if gui_enabled and not getattr(args, "nogui", False):
            ctx.run_gui()
        ctx.run_cli()
        await ctx.exit_event.wait()
        await ctx.shutdown()

    asyncio.run(run())

if __name__ == "__main__":
    main()
