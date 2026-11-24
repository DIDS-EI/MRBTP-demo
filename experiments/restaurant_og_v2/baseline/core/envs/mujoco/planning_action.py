"""Ground STRIPS models; effects are for planning, never applied to physics."""
from dataclasses import dataclass, field


@dataclass
class PlanningAction:
    name: str
    pre: set = field(default_factory=set)
    add: set = field(default_factory=set)
    del_set: set = field(default_factory=set)
    cost: float = 1.0

    def __post_init__(self):
        self.pre, self.add, self.del_set = set(self.pre), set(self.add), set(self.del_set)
        self.real_cost = self.cost
        if self.pre & self.add or self.add & self.del_set:
            raise ValueError("Planning models require disjoint pre/add and add/delete")

    def to_dict(self):
        return {"name": self.name, "pre": sorted(self.pre), "add": sorted(self.add),
                "del": sorted(self.del_set), "cost": self.cost}
