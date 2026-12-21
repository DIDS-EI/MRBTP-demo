"""Monitored partial-order FD plan using the repository's grounded PDDL wrapper."""
from examples.mr_bench.search import Space, fd_optimal
from examples.rank_chain_concurrency.executor import interferes


class FDMonitor:
    def __init__(self, actions, initial, goal):
        self.actions, self.goal = actions, goal
        self.calls, self.planning_s = 0, 0.
        self.replan(initial)
        self.plan_names = [a.name for a in self.plan]

    def replan(self, state):
        result = fd_optimal(Space(self.actions, state, self.goal), state, self.goal, timeout=5.)
        self.calls += 1
        self.planning_s += result["seconds"]
        self.status = result["status"]
        self.plan = result["plan"] or []
        self.done, self.running = {-1}, {}
        self.edges, self.links = {}, []
        producer = {l: -1 for l in state}
        for j, a in enumerate(self.plan):
            self.edges[j] = {i for i, b in enumerate(self.plan[:j]) if interferes(a, b)}
            for l in a.pre:
                self.edges[j].add(producer[l])
                self.links.append((producer[l], l, j))
            for l in a.delete:
                producer.pop(l, None)
            for l in a.add:
                producer[l] = j
        if self.status == "solved":
            self.links.extend((producer[l], l, len(self.plan)) for l in self.goal)

    def ready(self, state, running):
        # A required fact is live from its producer's report to its consumer's
        # report. A lost link stops dispatch until in-flight skills quiesce.
        if any(i in self.done and j not in self.done and l not in state
               for i, l, j in self.links):
            if running or self.calls >= 3:
                return []
            self.replan(state)
        self.candidates = {a.name: i for i, a in enumerate(self.plan)
                           if i not in self.done and a.name not in self.running
                           and self.edges[i] <= self.done and a.pre <= state}
        return [self.plan[i] for i in self.candidates.values()]

    def start(self, action):
        self.running[action.name] = self.candidates[action.name]

    def commit(self, action):
        self.done.add(self.running.pop(action.name))
