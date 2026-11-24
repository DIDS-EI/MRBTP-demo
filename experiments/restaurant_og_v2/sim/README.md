# sim/ —— 唯一物理时钟与执行器所有权

所有控制器先算控制量，由仿真层统一写入 `ctrl` 并推进物理，保证多机器人共享同一个时钟。

## 目录

| 文件 | 作用 |
|---|---|
| `base_world.py` | `ControlWorld`：注册控制器、校验执行器所有权不重叠、`compute()` 批量计算、原子写 `ctrl`、唯一调用 `mj_step` |
| `restaurant_world.py` | 四个餐厅任务的世界：job 调度、接触审计、稳定验收 |
| `recorder.py` | 轨迹 / 事件 / 证据记录 |

## 关键约束

- `register(controller)`：robot_id 唯一、绑定同一 model、所有权索引无重复且不越界。
- `compute()`：每个命令必须完整覆盖且仅覆盖本机所有权，否则抛错。
- 只有 `ControlWorld` 调用 `mj_step`；机器人控制器不得推进物理。
