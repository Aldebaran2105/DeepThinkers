from collections import Counter


def hungarian(costs):
    rows, columns = len(costs), len(costs[0])
    row_prices = [0] * (rows + 1)
    column_prices = [0] * (columns + 1)
    matching = [0] * (columns + 1)
    predecessor = [0] * (columns + 1)

    for row in range(1, rows + 1):
        matching[0] = row
        current = 0
        minimum = [float('inf')] * (columns + 1)
        seen = [False] * (columns + 1)
        while True:
            seen[current] = True
            active_row = matching[current]
            delta, target = float('inf'), 0
            for column in range(1, columns + 1):
                if seen[column]:
                    continue
                reduced_cost = costs[active_row - 1][column - 1] - row_prices[active_row] - column_prices[column]
                if reduced_cost < minimum[column]:
                    minimum[column] = reduced_cost
                    predecessor[column] = current
                if minimum[column] < delta:
                    delta, target = minimum[column], column
            for column in range(columns + 1):
                if seen[column]:
                    row_prices[matching[column]] += delta
                    column_prices[column] -= delta
                else:
                    minimum[column] -= delta
            current = target
            if matching[current] == 0:
                break
        while current:
            previous = predecessor[current]
            matching[current] = matching[previous]
            current = previous

    result = [0] * rows
    for column in range(1, columns + 1):
        if matching[column]:
            result[matching[column] - 1] = column - 1
    return result


def allocate(workers, demand):
    workers = sorted(workers, key=lambda worker: worker['worker_id'])
    dummy_penalty = 1 + sum(max(worker['branch_costs'].values(), default=0) for worker in workers)
    eligible = Counter(branch_id for worker in workers for branch_id in worker['branch_costs'])
    slots = [
        branch_id
        for branch_id in sorted(demand)
        for _ in range(min(demand[branch_id], eligible[branch_id]))
    ]
    costs = [
        [worker['branch_costs'].get(branch_id, 2 * dummy_penalty) for branch_id in slots]
        + [dummy_penalty] * len(workers)
        for worker in workers
    ]
    assignments = []
    unassigned_workers = []
    filled = Counter()
    for worker, column in zip(workers, hungarian(costs)):
        worker_id = worker['worker_id']
        if column >= len(slots):
            unassigned_workers.append(worker_id)
            continue
        branch_id = slots[column]
        assignments.append({'worker_id': worker_id, 'branch_id': branch_id, 'cost': worker['branch_costs'][branch_id]})
        filled[branch_id] += 1

    return {
        'assignments': assignments,
        'unassigned_workers': unassigned_workers,
        'unfilled_slots': [
            {'branch_id': branch_id, 'count': demand[branch_id] - filled[branch_id]}
            for branch_id in sorted(demand) if demand[branch_id] > filled[branch_id]
        ],
        'total_cost': sum(assignment['cost'] for assignment in assignments),
    }
