# demos/ —— 两个独立控制器验证

| 入口 | 验证内容 | 历史视频 |
|---|---|---|
| `spot_manipulation` | 原夹爪 Spot：抓提杆 / 持物前进转向 / 放桌 | `home_r1_spot/spot_controller_test/video.mp4` |
| `r1_manipulation` | R1 Pro：朝向导航 / 转弯持物 / 双指放置 | `home_r1_spot/r1_handle_test/video.mp4` |

每个目录含 `config.json` / `run.py` / `render.py`。`runners.py` 提供 `run_spot` / `run_r1`：控制走 `robots/` + `sim.ControlWorld`，冻结的标定 harness 仅提供场景与验收断言。原独立脚本 CLI 无 `--output` 时会拒绝实际运行，避免覆盖历史证据。

```bash
python -B demos/spot_manipulation/run.py --output outputs/reorganized/xxx
python -B demos/spot_manipulation/render.py --video --frames 12
```
