from core.behavior_tree.base_nodes.Condition import Condition
from py_trees.common import Status


class Clear(Condition):
    """No task object geometrically occupies the station support region."""
    def update(self):
        return Status.SUCCESS if self.name in self.env.world.observe() else Status.FAILURE
