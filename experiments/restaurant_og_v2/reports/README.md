# reports/ —— 结果页与导览生成

`index.py` 生成 `outputs/architecture.html`：统一架构导览、八项目入口、原视频映射与复现命令。

```bash
python -B reports/index.py
```

注意：用户选定的 `outputs/index.html` 由根目录 `report.py` + `armed_report.py` 生成，本目录**不覆盖**它。
