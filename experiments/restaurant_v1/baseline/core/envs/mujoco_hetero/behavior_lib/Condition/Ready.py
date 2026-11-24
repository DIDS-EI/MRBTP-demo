from core.envs.mujoco_hetero.nodes import PhysicalCondition

class Ready(PhysicalCondition):
    """Measured parked arm or stable stationary carrier, not just idle job flag."""
