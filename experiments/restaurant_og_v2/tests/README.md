# tests/ —— 回归与完整性检查

| 文件 | 覆盖 |
|---|---|
| `test_robot_interface.py` | 统一机器人协议：控制等价性、shadow 隔离、执行器所有权 |
| `test_restaurant_architecture.py` | 四餐厅任务原生世界与完整运行 |
| `test_garden_architecture.py` | 花园新链短时回归与控制对照 |
| `test_demo_entries.py` | 两演示完整记录、超时失败、重复输出保护 |
| `test_model_registry.py` | 六种机器人模型来源与能力声明 |
| `validate_architecture.py` | 八入口模型 / 资产 / 历史媒体哈希校验 |
| `check_integrity.py` | 源码语法、导览链接、原证据完整性 |

```bash
python -B tests/validate_architecture.py   # 不运行物理
python -B tests/test_robot_interface.py
```

`validate_architecture.py` 会核对 110 个历史证据文件哈希，任何改动都会暴露；`check_integrity.py` 检查全部源码语法与导览链接。
