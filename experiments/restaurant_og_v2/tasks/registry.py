"""六任务、两独立演示的唯一注册表；历史 media.source 必须是具体文件。"""
from pathlib import Path
import json

ROOT = Path(__file__).resolve().parents[1]
TASKS = {
    "fetch_go2_delivery": "og_fetch_go2",
    "triple_franka_relay": "og_triple_franka",
    "spot_fetch_return": "og_spot_fetch",
    "fetch_x2_delivery": "og_fetch_x2",
    "r1_dual_arm": "r1pro_demo",
    "garden_delivery": "armed_delivery",
}
DEMOS = ("spot_manipulation", "r1_manipulation")
ALL_NAMES = tuple(TASKS) + DEMOS


def get_config(name):
    if name not in ALL_NAMES:
        raise ValueError(f"未注册入口 {name}")
    group = "demos" if name in DEMOS else "tasks"
    config = json.loads((ROOT / group / name / "config.json").read_text())
    if config["name"] != name:
        raise ValueError("config.name 与注册名不一致")
    return config


def create_scene(name):
    config = get_config(name)
    if config["scene"] == "restaurant_brunch":
        from scenes.restaurant_brunch import RestaurantBrunchScene
        return RestaurantBrunchScene(config["legacy_id"])
    if config["scene"] == "garden":
        from scenes.garden import GardenScene
        return GardenScene()
    if config["scene"] == "r1_lab":
        from scenes.r1_lab import R1LabScene
        return R1LabScene()
    from demos import PublishedDemoScene
    return PublishedDemoScene(config)


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description="统一入口：不向 legacy required --task 转发 --all")
    parser.add_argument("--task", choices=ALL_NAMES)
    parser.add_argument("--all", action="store_true", help="选择全部六任务及两演示")
    parser.add_argument("--validate", action="store_true", help="只读编译并检查旧证据，不执行物理")
    parser.add_argument("--output", type=Path, help="--all 时为八入口的输出父目录")
    args = parser.parse_args(argv)
    if args.all == bool(args.task):
        parser.error("必须且只能指定 --task 或 --all")
    from tasks.entrypoints import run_entry
    selected = ALL_NAMES if args.all else (args.task,)
    codes = []
    for name in selected:
        forwarded = ["--validate"] if args.validate else []
        if args.output:
            forwarded += ["--output", str(args.output / name if args.all else args.output)]
        codes.append(run_entry(name, forwarded))
    return max(codes, default=0)


if __name__ == "__main__":
    raise SystemExit(main())
