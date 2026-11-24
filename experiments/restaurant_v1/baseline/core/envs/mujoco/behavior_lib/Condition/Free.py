from core.behavior_tree.base_nodes.Condition import Condition
from py_trees.common import Status


class Free(Condition):
    """Actual home pose, low joint speed, open hand and no running job."""
    def update(self):
        return Status.SUCCESS if self.name in self.env.world.observe() else Status.FAILURE
