"""Go2 自由基座慢爬适配器；保留原 IK 时钟。"""
from ..base import ShadowController
from ..components.legged import LeggedController


class Go2Controller(ShadowController):
    target_methods = {"command": "command", "navigate": "command"}

    def __init__(self, model, data, prefix, robot_id=None, *, terrain=None):
        super().__init__(model, data, prefix, robot_id)
        self.impl = LeggedController(model, self.shadow, prefix, "go2", terrain)
        self.impl.data = self.shadow
        self._set_owned([*self.impl.aids, *self.impl.arm_aids])

    def command(self, target_xy, yaw=0.):
        return self._call_component(self.impl, "command", target_xy, yaw)

    def _update_impl(self, dt):
        self.impl.update(self.shadow, dt)

    def _feedback(self):
        return self.impl.at_target(self.shadow), self.impl.state(self.shadow)
