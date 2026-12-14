"""Effect modules. Every effect is registered here and can be played "in" or "out"."""
from .base import Effect, FrameContext, FxLayers
from .magic_dust import MagicDust
from .portal import PortalEntry
from .smoke import PoofSmoke
from .teleport import Teleport

REGISTRY: dict[str, type[Effect]] = {cls.id: cls for cls in (PoofSmoke, Teleport, MagicDust, PortalEntry)}

__all__ = ["Effect", "FrameContext", "FxLayers", "REGISTRY", "PoofSmoke", "Teleport", "MagicDust", "PortalEntry"]
