import settings

class HOI4Settings(settings.Group):
    class GameFolder(settings.OptionalUserFolderPath):
        """The folder the modified game runs in. The client reads the event log from it and writes the unlocks file to it."""
        description = "Your HOI4 game folder"

    class ModsFolder(settings.OptionalUserFolderPath):
        """The folder where HOI4 mods are stored."""
        description = "Your HOI4 mods folder"

    game_folder: GameFolder = GameFolder("C:/Program Files (x86)/Steam/steamapps/common/Hearts of Iron IV/")
    mods_folder: ModsFolder = ModsFolder("C:/Users/User/Documents/Paradox Interactive/Hearts of Iron IV/")