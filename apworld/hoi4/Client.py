import logging
import asyncio

from CommonClient import CommonContext, get_base_parser, gui_enabled, server_loop
from . import Checks_GER

from .ModBuilder import build_mod, find_install_folder, find_user_folder, needs_rebuild

class Hoi4Context(CommonContext):

    game = "Hearts of Iron IV"
    items_handling = 0b111
    want_slot_data = True

    def __init__(self, address, password):
        super().__init__(address, password)
        self.background: set[asyncio.Task] = set()
        self.route = "fascist"

    async def server_auth(self, password_requested: bool = False):
        if password_requested and not self.password:
            await super().server_auth(password_requested)
        await self.get_username()
        await self.send_connect()

    def on_package(self, cmd: str, args: dict):
        if cmd == "Connected":
            if self.server_seed_name is None:
                logging.warning("Server seed name is not set")
                return

            logging.info("Received the args: %s", args)
            logging.info("Connected to server as slot: %s", self.slot)

            slot_data = args.get("slot_data", {})
            self.route = slot_data.get("route", "fascist")
            logging.info("Route set to: %s", self.route)
            logging.info("Slot data: %s", slot_data)

            install, user = find_install_folder(), find_user_folder()
            if needs_rebuild(install, user, self.route):
                result = build_mod(install, user, self.route, Checks_GER)
                logging.info(
                    "Built the mod: %d checks, %d gated focuses. Restart Hearts of Iron IV, "
                    + "then enable 'Archipelago HOI4' in the launcher.",
                    result.check_count,
                    result.gated_focus_count
                )

    def spawn_task(self, coro, name: str = None):
        task = asyncio.create_task(coro, name=name)
        self.background.add(task)
        task.add_done_callback(self.background.discard)
        return task

def main():
    parser = get_base_parser(description="HoI4 client")
    parser.add_argument("--name", default=None, help="Slot name to connect as.")
    args = parser.parse_args()
    logging.getLogger().setLevel(logging.INFO)

    async def run():
        ctx = Hoi4Context(args.connect, args.password)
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