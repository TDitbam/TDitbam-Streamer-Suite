"""Windows power plan that follows the game: High performance while one runs, else Balanced.

Used by the Optimizer worker. The plan is set only when a game starts or ends and
when the Optimizer stops, so a plan chosen by hand in between is left alone.
"""

import psutil

from .config_loader import get_targets, get_user_targets

BALANCED = "381b4222-f694-41f0-9685-ff5bb260df2e"
HIGH_PERFORMANCE = "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c"
SETTING = "game_power_plan"


def game_names(config):
    """Supported games, and the programs added by hand with the P-CORE rule."""
    own = {name for name, _rule in get_user_targets(config)}
    names = {name.casefold() for name, rule in get_targets(config)
             if name not in own or rule.strip().upper() == "P-CORE"}
    # Catalogs saved in December 2026 list this app.
    return names - {"streamersuite.exe"}


def find_game(config):
    """The process of a running game, or None."""
    names = game_names(config)
    for process in psutil.process_iter(["name"]):
        if (process.info.get("name") or "").casefold() in names:
            return process
    return None


class GamePowerPlan:
    def __init__(self, engine, logger, find=find_game):
        self._engine, self._logger, self._find = engine, logger, find
        self._enabled = False
        self._game = None
        self._playing = False

    def update(self, config):
        """Called at every Optimizer scan."""
        enabled = config.getboolean("Settings", SETTING, fallback=False)
        if not enabled:
            if self._enabled and self._playing:
                self._switch(BALANCED, "switched off")
            self._enabled = self._playing = False
            self._game = None
            return
        self._enabled = True
        # While the game runs, looking at its process is enough.
        if self._game is not None and self._game.is_running():
            return
        self._game = self._find(config)
        if self._game is not None and not self._playing:
            self._playing = True
            self._switch(HIGH_PERFORMANCE, self._game.info["name"])
        elif self._game is None and self._playing:
            self._playing = False
            self._switch(BALANCED, "the game was closed")

    def stop(self, resume=True):
        """The Optimizer stops. ``resume``: also apply the saved CPU limit again."""
        if self._enabled:
            self._switch(BALANCED, "Optimizer stopped", resume)
        self._enabled = self._playing = False
        self._game = None

    def _switch(self, plan, reason, resume=True):
        title = "High performance" if plan == HIGH_PERFORMANCE else "Balanced"
        try:
            if self._engine.switch_plan(plan):
                self._logger.info(f"Power plan: {title} ({reason})")
            if plan == BALANCED and resume:
                self._engine.resume_startup()
        except Exception as error:  # the Optimizer must go on
            self._logger.warning(f"Power plan {title} ({reason}): {error}")
