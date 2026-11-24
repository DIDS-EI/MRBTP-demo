# tasks/ —— 六个任务入口

每个任务目录含 `config.json`（场景、机器人、历史 media 来源）、`run.py`（执行）、`render.py`（只读回放）。

| 入口名 | 任务 | 结果页对应 | 历史视频 |
|---|---|---|---|
| `fetch_go2_delivery` | 双 Fetch + Go2 分区送餐 | 01 | `outputs/og_fetch_go2/video.mp4` |
| `triple_franka_relay` | 三臂 Franka 分站接力 | 02 | `outputs/og_triple_franka/video.mp4` |
| `spot_fetch_return` | Spot 越门槛 + Fetch 卸货 | 03 | `outputs/og_spot_fetch/video.mp4` |
| `fetch_x2_delivery` | 双 Fetch + X2 分拣 | 04 | `outputs/og_fetch_x2/video.mp4` |
| `r1_dual_arm` | R1 Pro 双臂抓放 | 05 | `r1pro_demo/video.mp4` |
| `garden_delivery` | Spot 提杆送货 + R1 接力 | 06 | `home_r1_spot/armed_delivery/video.mp4` |

## 统一入口

| 文件 | 作用 |
|---|---|
| `registry.py` | 六任务 + 两 demo 的唯一注册表；`get_config` / `create_scene` |
| `entrypoints.py` | `run_entry`：`run --validate` / `--output`，`render --preview` / `--video` |
| `restaurant_runner.py` | 四餐厅任务的原生 runner（用 `robots/` + `sim/`） |

```bash
python -B tasks/registry.py --task <name>        # 或 python -m tasks --task <name>
python -B tasks/triple_franka_relay/run.py --output outputs/reorganized/xxx
python -B tasks/triple_franka_relay/render.py --video --frames 12
```

- `--validate`：只编译场景、校验历史证据，不执行物理。
- 新运行输出统一在 `outputs/reorganized/`，不覆盖旧 `outputs/<task>/`。
