"""FluentBooking pack registration (v0.7 Track B, M-B1)."""
from __future__ import annotations

from .. import REGISTRY, register
from .pack import SPEC

if SPEC.id not in REGISTRY:
    register(SPEC)

__all__ = ["SPEC"]
