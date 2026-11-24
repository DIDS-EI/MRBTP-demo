"""Native MuJoCo backend. Import explicitly to register make_backend('mujoco')."""
from .backend import MuJoCoBackend, load_spec

__all__ = ["MuJoCoBackend", "load_spec"]
