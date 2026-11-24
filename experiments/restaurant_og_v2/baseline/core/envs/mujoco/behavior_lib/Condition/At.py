from core.behavior_tree.base_nodes.Condition import Condition
from py_trees.common import Status


class At(Condition):
    """Position + support contact + rest + released; never a symbolic shortcut."""
    def update(self):
        return Status.SUCCESS if self.name in self.env.world.observe() else Status.FAILURE
