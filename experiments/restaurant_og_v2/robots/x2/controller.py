"""X2 保留接触载荷估计、原 PID 与 mixer。"""
from ..base import ShadowController
from ..components.drone import DroneController


class X2Controller(ShadowController):
    target_methods = {"command": "command", "move": "command"}

    def __init__(self, model, data, prefix, robot_id=None):
        super().__init__(model, data, prefix, robot_id)
        self.impl = DroneController(model, self.shadow, prefix)
        self.impl.data = self.shadow
        self._set_owned(self.impl.motor_ids)

    def command(self, target_xyz, yaw=0.):
        return self._call_component(self.impl, "command", target_xyz, yaw)

    def _update_impl(self, dt):
        self.impl.update(self.shadow, dt)

    def _feedback(self):
        return self.impl.at_target(self.shadow), self.impl.state(self.shadow)


DroneRobotController = X2Controller
