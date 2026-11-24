from core.envs.mujoco_hetero.nodes import PhysicalAction

class FlyLoaded(PhysicalAction):
    """X2: ascend, fly, descend, contact landing, stop all four motors."""
    num_args = 4
