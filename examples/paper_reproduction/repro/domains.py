"""domains.py —— 论文两个仿真场景的 STRIPS 域（逐字节移植自重构前的 MRBTP 老版本）。

(a) **Warehouse Management**（Table 1 / Figure 4）
    来源：``mabtpg/envs/gridenv/minigrid_computation_env/behavior_lib/Action/
          {OpenRoom,MovePackage}.py`` + ``test_experiment/exp1_*/exp3_baselines`` 实验脚本。
    动作谓词 2 个、条件谓词 4 个：IsOpen / IsClose / IsHolding / IsInRoom（附录 Table 5）。

(b) **Home Service / VirtualHome**（Table 2 / 3 / 4）
    来源：``mabtpg/envs/virtualhome/tools.py``（物体类别）、
          ``behavior_lib/Action/*.py`` 的 ``get_planning_action_list``（13 个可展开动作）、
          ``envs/vh_computation_env.py`` 的 ``check_conflict``。
    论文附录 Table 5 列出的 13 个动作谓词、附录 C 的 LLM prompt 占位符都在这里落地。

均为纯符号状态（谓词字符串集合），不依赖 Unity / MiniGrid 渲染。
"""
from __future__ import annotations

import math
import random
from typing import Dict, Iterable, List, Sequence, Set, Tuple

from .core import Action

# =========================================================================== #
# (a) Warehouse Management
# =========================================================================== #

def warehouse_start_goal(num_rooms: int = 4, target_room_ls: Sequence[int] | None = None):
    """构造初始状态与目标（论文附录 C：包在镜像房间，门初始关闭）。"""
    if target_room_ls is None:
        target_room_ls = list(range(num_rooms - 1, -1, -1))   # 老版本固定的镜像映射
    start: Set[str] = set()
    goal: Set[str] = set()
    for pkg_id, room_id in enumerate(target_room_ls):
        goal.add(f"IsInRoom(package-{pkg_id},room-{room_id})")
        start.add(f"IsInRoom(package-{pkg_id},room-{pkg_id})")
        start.add(f"IsClose(room-{pkg_id})")
    return frozenset(start), frozenset(goal), list(target_room_ls)


def warehouse_action_pool(num_rooms: int = 4,
                          target_room_ls: Sequence[int] | None = None) -> List[Action]:
    """逐字节移植 OpenRoom.py / MovePackage.py 的 get_planning_action_list。"""
    if target_room_ls is None:
        target_room_ls = list(range(num_rooms - 1, -1, -1))
    pool: List[Action] = []
    for i in range(num_rooms):
        pool.append(Action(
            name=f"OpenRoom_{i}(agent)",
            pre=frozenset({f"IsClose(room-{i})"}),
            add=frozenset({f"IsOpen(room-{i})"}),
            del_set=frozenset({f"IsClose(room-{i})"}),
            duration=2,                      # OpenRoom.py:26 act_max_step
        ))
    for i in range(num_rooms):
        src, dst = i, target_room_ls[i]
        pool.append(Action(
            name=f"MovePackage_{i}(agent)",
            pre=frozenset({
                f"IsOpen(room-{src})",
                f"IsOpen(room-{dst})",
                f"IsInRoom(package-{i},room-{src})",
            }),
            add=frozenset({f"IsInRoom(package-{i},room-{dst})"}),
            del_set=frozenset({f"IsInRoom(package-{i},room-{src})"}),
            duration=3,                      # MovePackage.py:29 act_max_step
        ))
    return pool


def assign_actions(
    pool: Sequence[Action], num_agent: int, alpha: float, rng: random.Random
) -> List[List[Action]]:
    """论文附录 C「Action Allocation Process Based on Homogeneity (α)」。

    ``k = ceil(α * num_agent)``（至少 1）：每个动作类别先随机分给一个唯一机器人，
    再随机冗余分给另外 k-1 个机器人。α=1 → 人人都会所有动作（完全同构）；
    α=0 → 每个动作只有一个机器人会（完全异构）。
    逐字节对齐老版本 ``generate_agents_actions``（exp1 / exp3 脚本）。
    """
    num_cls = len(pool)
    k = max(1, math.ceil(alpha * num_agent))
    remain = [k for _ in range(num_cls)]
    already: List[Set[int]] = [set() for _ in range(num_cls)]
    idx_lists: List[List[int]] = [[] for _ in range(num_agent)]

    available = list(range(num_cls))
    for agent in range(num_agent):
        if not available:
            break
        chosen = rng.choice(available)
        available.remove(chosen)
        idx_lists[agent].append(chosen)
        remain[chosen] -= 1
        already[chosen].add(agent)

    for cls_idx in range(num_cls):
        avail_agents = [a for a in range(num_agent) if a not in already[cls_idx]]
        take = min(remain[cls_idx], len(avail_agents))
        for a in rng.sample(avail_agents, take):
            idx_lists[a].append(cls_idx)

    out: List[List[Action]] = []
    for j, idxs in enumerate(idx_lists):
        acts = []
        for idx in idxs:
            a = pool[idx]
            acts.append(Action(
                name=a.name.replace("(agent)", f"(agent-{j})"),
                pre=a.pre, add=a.add, del_set=a.del_set,
                cost=a.cost, duration=a.duration, kind=a.kind,
            ))
        out.append(acts)
    return out


def build_warehouse(num_agent: int = 4, alpha: float = 1.0, *,
                    num_rooms: int = 4, shuffle_goal: bool = False,
                    rng: random.Random | None = None,
                    target_room_ls: Sequence[int] | None = None):
    """返回 (action_lists, start, goal)。

    ``target_room_ls`` 可由调用方按老版本
    ``exp3_baselines/generate_solvable_configuration()`` 的
    ``random.choice(available_rooms)`` 逐个不放回方式生成后传入，
    用于让 500-trial 的随机流与论文逐字节一致。
    """
    rng = rng or random.Random(0)
    if target_room_ls is not None:
        target = list(target_room_ls)
    else:
        target = list(range(num_rooms - 1, -1, -1))
        if shuffle_goal:                   # 简化的随机可解目标（非论文随机流）
            target = list(range(num_rooms))
            rng.shuffle(target)
    start, goal, target = warehouse_start_goal(num_rooms, target)
    pool = warehouse_action_pool(num_rooms, target)
    action_lists = assign_actions(pool, num_agent, alpha, rng)
    return action_lists, start, goal


def legacy_random_target(rng: random.Random, num_rooms: int = 4) -> List[int]:
    """老版本 ``generate_solvable_configuration()`` 的目标房间生成（逐字节）。

    注意与 ``rng.shuffle(list(range(num_rooms)))`` **不等价**：两者虽然都产生
    均匀随机排列，但消耗 Mersenne Twister 的次数/位置不同，会让 500 个 trial
    的问题实例序列整体错位，进而使 TS/RS 均值出现 ±2~3% 的抽样差异。
    """
    available = list(range(num_rooms))
    target: List[int] = []
    for _ in range(num_rooms):
        room = rng.choice(available)
        available.remove(room)
        target.append(room)
    return target


def normalized_alpha(p: float, num_agent: int) -> float:
    """Figure 4 横轴：论文把 homogeneity_probability p 归一化成 α∈[0,1]。

    4 robots: p∈{0.25,0.5,0.75,1} → α∈{0,0.33,0.67,1}
    8 robots: p∈{1/8..1}          → α∈{0,..,1}（论文刻度 0,0.29,0.57,0.86,1）
    """
    return (p * num_agent - 1.0) / (num_agent - 1.0)


# =========================================================================== #
# (b) Home Service / VirtualHome
# =========================================================================== #
# 逐字节移植 mabtpg/envs/virtualhome/tools.py:get_classify_objects_dic
SURFACES = {"kitchentable", "towelrack", "bench", "kitchencabinet", "mousemat",
            "boardgame", "coffeetable", "fryingpan", "radio", "cuttingboard",
            "floor", "tvstand", "bathroomcounter", "oventray", "chair",
            "kitchencounter", "rug", "bookshelf", "nightstand", "cabinet",
            "desk", "stove", "bed", "sofa", "plate", "bathroomcabinet", "table"}

GRABBABLE = {"sundae", "toothpaste", "clothesshirt", "crackers", "pudding", "alcohol",
             "boardgame", "wallphone", "remotecontrol", "whippedcream", "hanger",
             "cutlets", "candybar", "wine", "toiletpaper", "slippers", "cereal", "apple",
             "magazine", "wineglass", "milk", "cupcake", "folder", "wallpictureframe",
             "cellphone", "coffeepot", "crayons", "box", "fryingpan", "radio", "chips",
             "cuttingboard", "lime", "mug", "rug", "carrot", "cutleryfork", "clothespile",
             "notes", "plum", "cookingpot", "toy", "salmon", "peach", "condimentbottle",
             "hairproduct", "salad", "mouse", "clock", "washingsponge", "bananas",
             "dishbowl", "oventray", "chocolatesyrup", "creamybuns", "pear", "chair",
             "condimentshaker", "bellpepper", "paper", "plate", "facecream", "breadslice",
             "candle", "towelrack", "pancake", "cutleryknife", "kitchenknife", "milkshake",
             "dishwashingliquid", "keyboard", "towel", "toothbrush", "book", "juice",
             "waterglass", "barsoap", "mincedmeat", "clothespants", "chicken",
             "poundcake", "pillow", "pie", "rag", "duster", "papertowel", "brush"}

CAN_OPEN = {"coffeemaker", "cookingpot", "toothpaste", "coffeepot", "kitchencabinet",
            "washingmachine", "window", "printer", "curtains", "closet", "box",
            "microwave", "hairproduct", "dishwasher", "radio", "fridge", "toilet", "book",
            "garbagecan", "magazine", "nightstand", "cabinet", "milk", "desk", "stove",
            "door", "folder", "clothespile", "bathroomcabinet", "oven"}

CONTAINERS = {"coffeemaker", "kitchencabinet", "washingmachine", "printer", "toaster",
              "closet", "box", "microwave", "dishwasher", "fryingpan", "fridge", "toilet",
              "garbagecan", "sink", "bookshelf", "nightstand", "cabinet", "stove",
              "folder", "clothespile", "bathroomcabinet", "oven", "cookingpot", "desk"}

HAS_SWITCH = {"coffeemaker", "cellphone", "candle", "faucet", "washingmachine", "printer",
              "wallphone", "remotecontrol", "computer", "toaster", "microwave",
              "dishwasher", "clock", "radio", "lightswitch", "fridge", "tablelamp",
              "stove", "tv", "oven"}

CATEGORIES: Dict[str, Set[str]] = {
    "SURFACES": SURFACES,
    "CAN_OPEN": CAN_OPEN,
    "CONTAINERS": CONTAINERS,
    "GRABBABLE": GRABBABLE,
    "HAS_SWITCH": HAS_SWITCH,
}

# 动作时长（逐字节移植各 Action.__init__ 的 act_max_step）
VH_DURATION = {
    "Walk": 30, "Open": 10, "Close": 5,
    "RightGrab": 2, "LeftGrab": 2, "RightPut": 2, "LeftPut": 2,
    "RightPutIn": 2, "LeftPutIn": 2, "RightGrabFrom": 2, "LeftGrabFrom": 2,
    "SwitchOn": 2, "SwitchOff": 2,
}


def filter_objects_to_get_category(objects: Iterable[str]) -> Dict[str, Set[str]]:
    """VHCompEnv.filter_objects_to_get_category：按当前任务 objects 求类别交集。"""
    objs = set(objects)
    return {cat: (members & objs) for cat, members in CATEGORIES.items()}


def make_conflict_fn(num_agent: int):
    """VHCompEnv.check_conflict 的等价实现：互斥状态 → 条件不可同时成立。"""
    import re

    opposite = {
        "IsOpen": "IsClose", "IsClose": "IsOpen",
        "IsSwitchedOff": "IsSwitchedOn", "IsSwitchedOn": "IsSwitchedOff",
    }
    hand_opposite = {
        "IsLeftHandEmpty": "IsLeftHolding", "IsLeftHolding": "IsLeftHandEmpty",
        "IsRightHandEmpty": "IsRightHolding", "IsRightHolding": "IsRightHandEmpty",
    }

    def conflict(conds) -> bool:
        obj_state: Dict[str, Set[str]] = {}
        agent_state: Dict[str, Set[str]] = {f"agent-{i}": set() for i in range(num_agent)}
        is_near = False
        for c in conds:
            m = re.search(r"agent-\d+", c)
            aid = m.group() if m else None
            if "IsNear" in c:
                if is_near:
                    return True
                is_near = True
                continue
            for state, anti in opposite.items():
                if state in c:
                    arg = re.search(r"\((.*?)\)", c)
                    obj = arg.group(1) if arg else ""
                    if obj and obj in obj_state and anti in obj_state[obj]:
                        return True
                    obj_state.setdefault(obj, set()).add(state)
                    break
            if aid is not None:
                for state, anti in hand_opposite.items():
                    if state in c and anti in agent_state[aid]:
                        return True
                    if state in c:
                        agent_state[aid].add(state)
                        break
        return False

    return conflict


def build_vh_action_lists(objects: Sequence[str],
                          action_space: Sequence[Sequence[str]]) -> List[List[Action]]:
    """按每个机器人的 action_space 生成 grounded 动作模型。

    逐字节移植 13 个可展开动作的 ``get_planning_action_list``；
    ``can_be_expanded=False`` 的 Grab/Put/PutIn/RightGrabFrom/LeftGrabFrom 不进入
    规划动作空间（老版本 Env.create_action_model 只处理 can_be_expanded=True）。
    """
    cat = filter_objects_to_get_category(objects)
    # 固定枚举顺序：set 的迭代顺序受 PYTHONHASHSEED 影响，会让 grounded 动作的
    # 排列（进而 BT 的 Fallback 分支顺序、EC/TS/RS）在不同进程间漂移。
    # 排序后 500-trial 实验可逐位复现，且与重构前后的公平对比成为可能。
    all_objs = sorted(set(objects))
    surfaces = sorted(cat["SURFACES"])
    grabbable = sorted(cat["GRABBABLE"])
    containers = sorted(cat["CONTAINERS"])
    can_open = sorted(cat["CAN_OPEN"])
    has_switch = sorted(cat["HAS_SWITCH"])

    out: List[List[Action]] = []
    for i, space in enumerate(action_space):
        aid = f"agent-{i}"
        acts: List[Action] = []
        for pred in space:
            if pred == "Walk":
                for obj in all_objs:
                    acts.append(Action(
                        name=f"Walk({aid},{obj})",
                        pre=frozenset(),
                        add=frozenset({f"IsNear({aid},{obj})"}),
                        del_set=frozenset(f"IsNear({aid},{p})" for p in all_objs if p != obj),
                        duration=VH_DURATION["Walk"],
                    ))
            elif pred in ("RightGrab", "LeftGrab"):
                side = "Right" if pred.startswith("Right") else "Left"
                for obj in grabbable:
                    acts.append(Action(
                        name=f"{pred}({aid},{obj})",
                        pre=frozenset({f"Is{side}HandEmpty({aid})", f"IsNear({aid},{obj})"}),
                        add=frozenset({f"Is{side}Holding({aid},{obj})",
                                       f"Is{side}HandFull({aid})"}),
                        del_set=(frozenset({f"Is{side}HandEmpty({aid})"})
                                 | frozenset(f"IsOn({obj},{p})" for p in surfaces)
                                 | frozenset(f"IsIn({obj},{p})" for p in containers)),
                        duration=VH_DURATION[pred],
                    ))
            elif pred in ("RightPut", "LeftPut"):
                side = "Right" if pred.startswith("Right") else "Left"
                for obj in grabbable:
                    for place in surfaces:
                        acts.append(Action(
                            name=f"{pred}({aid},{obj},{place})",
                            pre=frozenset({f"Is{side}Holding({aid},{obj})",
                                           f"IsNear({aid},{place})"}),
                            add=frozenset({f"Is{side}HandEmpty({aid})",
                                           f"IsOn({obj},{place})"}),
                            del_set=frozenset({f"Is{side}Holding({aid},{obj})",
                                               f"Is{side}HandFull({aid})"}),
                            duration=VH_DURATION[pred],
                        ))
            elif pred in ("RightPutIn", "LeftPutIn"):
                side = "Right" if pred.startswith("Right") else "Left"
                for obj in grabbable:
                    for place in containers:
                        pre = {f"Is{side}Holding({aid},{obj})", f"IsNear({aid},{place})"}
                        if place in can_open:
                            pre.add(f"IsOpen({place})")
                        acts.append(Action(
                            name=f"{pred}({aid},{obj},{place})",
                            pre=frozenset(pre),
                            add=frozenset({f"Is{side}HandEmpty({aid})",
                                           f"IsIn({obj},{place})"}),
                            del_set=frozenset({f"Is{side}Holding({aid},{obj})",
                                               f"Is{side}HandFull({aid})"}),
                            duration=VH_DURATION[pred],
                        ))
            elif pred == "Open":
                for obj in can_open:
                    acts.append(Action(
                        name=f"Open({aid},{obj})",
                        pre=frozenset({f"IsClose({obj})", f"IsNear({aid},{obj})",
                                       f"IsLeftHandEmpty({aid})"}),
                        add=frozenset({f"IsOpen({obj})"}),
                        del_set=frozenset({f"IsClose({obj})"}),
                        duration=VH_DURATION["Open"],
                    ))
            elif pred == "Close":
                for obj in can_open:
                    acts.append(Action(
                        name=f"Close({aid},{obj})",
                        pre=frozenset({f"IsOpen({obj})", f"IsNear({aid},{obj})",
                                       f"IsLeftHandEmpty({aid})"}),
                        add=frozenset({f"IsClose({obj})"}),
                        del_set=frozenset({f"IsOpen({obj})"}),
                        duration=VH_DURATION["Close"],
                    ))
            elif pred in ("SwitchOn", "SwitchOff"):
                on = pred == "SwitchOn"
                cur, nxt = ("IsSwitchedOff", "IsSwitchedOn") if on else ("IsSwitchedOn", "IsSwitchedOff")
                for obj in has_switch:
                    acts.append(Action(
                        name=f"{pred}({aid},{obj})",
                        pre=frozenset({f"IsLeftHandEmpty({aid})", f"IsNear({aid},{obj})",
                                       f"{cur}({obj})"}),
                        add=frozenset({f"{nxt}({obj})"}),
                        del_set=frozenset({f"{cur}({obj})"}),
                        duration=VH_DURATION[pred],
                    ))
            # 其余（Grab/Put/PutIn/*GrabFrom）can_be_expanded=False，忽略
        out.append(acts)
    return out


def vh_start_state(json_data: dict) -> frozenset:
    """02_load_json_evaluate.py:103-119：init_state + 每个 agent 左右手为空。"""
    start = set(json_data["init_state"])
    n = len(json_data["action_space"])
    for i in range(n):
        start.add(f"IsRightHandEmpty(agent-{i})")
        start.add(f"IsLeftHandEmpty(agent-{i})")
    return frozenset(start)
