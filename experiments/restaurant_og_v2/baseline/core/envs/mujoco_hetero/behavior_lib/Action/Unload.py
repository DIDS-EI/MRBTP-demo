from core.envs.mujoco_hetero.nodes import PhysicalAction

class Unload(PhysicalAction):
    """Fetch: stable carrier tray -> target, release and return home."""
    num_args = 5
