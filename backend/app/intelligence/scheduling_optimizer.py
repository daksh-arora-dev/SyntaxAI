from collections import defaultdict
from datetime import datetime


def schedule(slots, count, min_gap_hours=0):
    from ortools.sat.python import cp_model

    model = cp_model.CpModel()
    choices = [model.new_bool_var(str(i)) for i in range(len(slots))]
    model.add(sum(choices) == count)
    by_day = defaultdict(list)
    for index, slot in enumerate(slots):
        by_day[datetime.fromisoformat(slot["at"]).date()].append(choices[index])
    for group in by_day.values():
        model.add(sum(group) <= 1)
    if min_gap_hours:
        times = [datetime.fromisoformat(s["at"]) for s in slots]
        for i, at in enumerate(times):
            for j in range(i):
                if abs((at - times[j]).total_seconds()) < min_gap_hours * 3600:
                    model.add(choices[i] + choices[j] <= 1)
    model.maximize(sum(choice * slot["score"] for choice, slot in zip(choices, slots)))
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = 5
    solver.parameters.num_search_workers = 1
    if solver.solve(model) not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raise ValueError("Provide slots on more distinct dates.")
    selected = [s["at"] for choice, s in zip(choices, slots) if solver.value(choice)]
    return sorted(selected, key=datetime.fromisoformat)
