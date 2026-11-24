from core.behavior_tree.base_nodes.Condition import Condition
from py_trees.common import Status


class Capable(Condition):
    """Explicit robot route capability from scenario configuration."""
    def update(self):
        return Status.SUCCESS if self.name in self.env.world.observe() else Status.FAILURE
