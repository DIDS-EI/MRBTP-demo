from core.envs.mujoco_hetero.nodes import PhysicalCondition

class Docked(PhysicalCondition):
    """Real carrier position and standstill; drone additionally landed/stopped."""
