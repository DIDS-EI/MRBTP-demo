# rendering/ —— 只读视频回放

`replay.py` 用独立 `MjData` 从**本次成功**的 `scene.xml` + `trajectory.npz` 回放，不重跑控制器、不推进物理。

- `--preview`：抽一帧预览；`--video`：连续抽帧编码（FPS=12，帧数 1..120）。
- 不借用历史轨迹冒充新运行；生成 `video_metadata.json` 记录来源哈希与回放参数。
- 完整三分屏 / 长视频仍由冻结的历史渲染脚本负责（如 `home_r1_spot/render_armed_delivery.py`）。
