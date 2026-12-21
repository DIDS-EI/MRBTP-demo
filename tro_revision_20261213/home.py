"""Check the same commit-epoch candidate definition on archived atomic VH tasks."""
from replay import runner, run, write_csv, PSI
from dispatchers import ABL
from examples.rank_chain_concurrency import certified_subtrees as vh


def main():
    vh._init()
    records = []
    for level in vh.LEVELS:
        for task, _, _ in vh.load_task_bundle(level):
            case, duration, _ = vh.ground(task, [])
            vh._ENV = vh._ConflictEnv(vh.make_conflict_fn(case.robots))
            try:
                p = runner.PhysicalPolicy(case, time_limit=60.)
            except vh.PlanningTimeout:
                records.append(dict(level=level, scene=case.name, reason="planning_timeout"))
                continue
            for rule in (PSI, ABL):
                record, _, _ = run(p, rule, duration, horizon=4000)
                record["ticks"] = round(1000*record.pop("time_s"))
                for field in ("bound_s", "dmax_s", "delta_ms", "period_ms", "busy_ms"):
                    record.pop(field, None)
                records.append(dict(level=level, **record))
        write_csv("home.csv", records)
        print(level, len(records), flush=True)


if __name__ == "__main__":
    main()
