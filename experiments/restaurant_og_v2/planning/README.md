# planning/ —— 路径规划

| 文件 | 作用 |
|---|---|
| `navigation.py` | 统一碰撞栅格 A* 与 `NavigationError`；纯静态几何，不写物理位姿 |
| `legacy.py` | 旧规划接口兼容 |

`sim/` 与 `tasks/` 已改从本目录导入 `CollisionGrid`（不再 import 根目录 `navigation.py`）。规划器只回答「哪里能走」，实际移动仍由 `robots/` 控制器输出、`sim/` 推进。
