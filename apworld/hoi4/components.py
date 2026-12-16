from worlds.LauncherComponents import Component, Type, components, launch

def run_client(*args: str) -> None:
    from .Client import main
    launch(main, name="HoI4 Client", args=args)

components.append(Component(
    display_name="HoI4 Client",
    game_name="Hearts of Iron IV",
    func=run_client,
    component_type=Type.CLIENT
))