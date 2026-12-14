"""Presence state machine: decides which effect may run and what the person's visibility is.

    IDLE ──exit──▶ DISAPPEARING ──done──▶ INVISIBLE ──enter──▶ ENTERING ──done──▶ VISIBLE
      ▲                 │ cancel                                    │ cancel          │
      └──── reset ──────┴──────────▶ (back to previous state) ◀────┘          exit ─┘

* Only one effect runs at a time; triggers that conflict with the current state are
  rejected with a human-readable reason instead of being queued or overlapping.
* Thread-safe: the UI thread triggers, the render thread advances and renders.
"""
from __future__ import annotations

import random
import threading
from dataclasses import dataclass
from enum import Enum
from typing import Callable, Optional

from ..fx import REGISTRY
from ..fx.base import Alpha, Effect, FrameContext, FxLayers


class PresenceState(str, Enum):
    IDLE = "IDLE"
    ENTERING = "ENTERING"
    VISIBLE = "VISIBLE"
    DISAPPEARING = "DISAPPEARING"
    INVISIBLE = "INVISIBLE"

    @property
    def busy(self) -> bool:
        return self in (PresenceState.ENTERING, PresenceState.DISAPPEARING)

    @property
    def shown(self) -> bool:
        return self in (PresenceState.IDLE, PresenceState.VISIBLE)


@dataclass
class TriggerResult:
    ok: bool
    message: str
    effect: str = ""


class EffectDirector:
    def __init__(self, duration_scale: float = 1.0, density: float = 1.0, shake: bool = True,
                 registry: dict[str, type[Effect]] | None = None, seed: int | None = None) -> None:
        self.registry = registry or REGISTRY
        self.duration_scale = duration_scale
        self.density = density
        self.shake = shake
        self._state = PresenceState.IDLE
        self._prev_state = PresenceState.IDLE
        self._effect: Optional[Effect] = None
        self._lock = threading.RLock()
        self._rng = random.Random(seed)
        self._listeners: list[Callable[[PresenceState, PresenceState], None]] = []
        self.completed = 0
        self.last_effect = ""

    # ----------------------------------------------------------------- queries
    @property
    def state(self) -> PresenceState:
        return self._state

    @property
    def active_effect(self) -> Optional[Effect]:
        return self._effect

    @property
    def progress(self) -> float:
        e = self._effect
        return e.p if e is not None else 0.0

    def add_listener(self, fn: Callable[[PresenceState, PresenceState], None]) -> None:
        self._listeners.append(fn)

    def _set_state(self, new: PresenceState) -> None:
        old = self._state
        if new == old:
            return
        self._state = new
        for fn in list(self._listeners):
            try:
                fn(old, new)
            except Exception:
                pass

    def _make(self, effect_id: str, direction: str) -> Effect:
        cls = self.registry[effect_id]
        return cls(direction, duration_scale=self.duration_scale, density=self.density, shake=self.shake)

    # ---------------------------------------------------------------- triggers
    def request_exit(self, effect_id: str) -> TriggerResult:
        with self._lock:
            if effect_id not in self.registry:
                return TriggerResult(False, f"Unknown effect '{effect_id}'")
            if self._state.busy:
                return TriggerResult(False, f"Wait — already {self._state.value.lower()}")
            if self._state == PresenceState.INVISIBLE:
                return TriggerResult(False, "You're already invisible")
            self._prev_state = self._state
            self._effect = self._make(effect_id, "out")
            self.last_effect = effect_id
            self._set_state(PresenceState.DISAPPEARING)
            return TriggerResult(True, f"{self.registry[effect_id].name} — vanishing!", effect_id)

    def request_enter(self, effect_id: str) -> TriggerResult:
        with self._lock:
            if effect_id not in self.registry:
                return TriggerResult(False, f"Unknown effect '{effect_id}'")
            if self._state.busy:
                return TriggerResult(False, f"Wait — already {self._state.value.lower()}")
            if self._state.shown:
                return TriggerResult(False, "You're already visible — EXIT first")
            self._prev_state = self._state
            self._effect = self._make(effect_id, "in")
            self.last_effect = effect_id
            self._set_state(PresenceState.ENTERING)
            return TriggerResult(True, f"{self.registry[effect_id].name} — here they come!", effect_id)

    def request_random(self) -> TriggerResult:
        with self._lock:
            if self._state.busy:
                return TriggerResult(False, f"Wait — already {self._state.value.lower()}")
            choices = [k for k in self.registry if k != self.last_effect] or list(self.registry)
            pick = self._rng.choice(choices)
            if self._state == PresenceState.INVISIBLE:
                return self.request_enter(pick)
            return self.request_exit(pick)

    def toggle(self, effect_id: str) -> TriggerResult:
        with self._lock:
            if self._state == PresenceState.INVISIBLE:
                return self.request_enter(effect_id)
            return self.request_exit(effect_id)

    def cancel(self) -> TriggerResult:
        """ESC: abort the running effect and snap back to the state before it."""
        with self._lock:
            if self._effect is None:
                return TriggerResult(False, "Nothing to cancel")
            self._effect = None
            self._set_state(self._prev_state)
            return TriggerResult(True, "Effect cancelled")

    def reset(self) -> TriggerResult:
        with self._lock:
            self._effect = None
            self._set_state(PresenceState.IDLE)
            return TriggerResult(True, "Reset — you're visible")

    def hide_instantly(self) -> TriggerResult:
        with self._lock:
            self._effect = None
            self._set_state(PresenceState.INVISIBLE)
            return TriggerResult(True, "Hidden")

    # --------------------------------------------------------------- per frame
    def update(self, dt: float, ctx: FrameContext) -> None:
        with self._lock:
            e = self._effect
            if e is None:
                return
            e.update(min(dt, 0.1), ctx)  # clamp: a stalled frame must not skip the whole effect
            if e.done:
                self._effect = None
                self.completed += 1
                self._set_state(PresenceState.INVISIBLE if e.direction == "out" else PresenceState.VISIBLE)

    def frame_params(self, ctx: FrameContext, fx: FxLayers) -> Alpha:
        """Render the active effect into ``fx`` and return the person's visibility."""
        with self._lock:
            e = self._effect
            if e is not None:
                alpha = e.person_alpha(ctx)
                e.render(ctx, fx)
                return alpha
            return 0.0 if self._state == PresenceState.INVISIBLE else 1.0
