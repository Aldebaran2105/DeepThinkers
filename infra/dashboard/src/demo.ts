export type Branch = {
  id: string;
  name: string;
  district: string;
  occupancy: number;
  capacity: number;
  staff: number;
  target: number;
};

export const initialBranches: Branch[] = [
  { id: 'mi', name: 'Miraflores', district: 'Lima Centro', occupancy: 76, capacity: 80, staff: 7, target: 10 },
  { id: 'si', name: 'San Isidro', district: 'Lima Centro', occupancy: 63, capacity: 90, staff: 11, target: 10 },
  { id: 'su', name: 'Surco', district: 'Lima Sur', occupancy: 51, capacity: 60, staff: 6, target: 8 },
  { id: 'ln', name: 'Los Olivos', district: 'Lima Norte', occupancy: 82, capacity: 80, staff: 6, target: 8 },
  { id: 'lm', name: 'La Molina', district: 'Lima Este', occupancy: 37, capacity: 60, staff: 8, target: 7 },
  { id: 'pb', name: 'Pueblo Libre', district: 'Lima Centro', occupancy: 46, capacity: 60, staff: 7, target: 7 },
  { id: 'sm', name: 'San Miguel', district: 'Lima Oeste', occupancy: 43, capacity: 65, staff: 6, target: 8 },
  { id: 'jm', name: 'Jesús María', district: 'Lima Centro', occupancy: 66, capacity: 80, staff: 8, target: 9 },
  { id: 'co', name: 'Comas', district: 'Lima Norte', occupancy: 51, capacity: 75, staff: 7, target: 8 },
  { id: 'at', name: 'Ate', district: 'Lima Este', occupancy: 57, capacity: 70, staff: 7, target: 9 },
];

const weeks = ['3 nov', '10 nov', '17 nov', '24 nov', '1 dic', '8 dic', '15 dic', '22 dic'];
const baseDemand = [1365, 1410, 1590, 1510, 1785, 1680, 1970, 2130];
const previousDemand = [1150, 1280, 1320, 1300, 1510, 1430, 1620, 1725];

export const periods = { '4 semanas': 4, '8 semanas': 8 } as const;
export type Period = keyof typeof periods;

export const count = (value: number) => new Intl.NumberFormat('es-PE').format(value);
export const occupancyRate = (branch: Branch) => Math.round(branch.occupancy / branch.capacity * 1000) / 10;

export function demandSeries(period: Period) {
  return weeks.map((label, index) => ({
    label,
    expected: baseDemand[index],
    previous: previousDemand[index],
  })).slice(-periods[period]);
}

export function branchStatus(branch: Branch) {
  if (branch.occupancy > branch.capacity) return { type: 'full', label: 'Saturada ? sobre aforo' };
  if (branch.occupancy === branch.capacity) return { type: 'full', label: 'Saturada ? aforo completo' };
  if (branch.occupancy / branch.capacity >= 0.8) return { type: 'busy', label: 'Alta ocupación' };
  return { type: 'normal', label: 'Óptima' };
}

const candidateCosts = [
  [18, 8, 24, 38, 34, 14, 19, 12, 34, 41],
  [14, 22, 9, 28, 11, 17, 23, 18, 31, 15],
  [20, 24, 27, 11, 35, 13, 17, 15, 10, 37],
  [27, 30, 13, 29, 7, 21, 29, 22, 35, 9],
  [12, 9, 18, 26, 24, 15, 20, 10, 29, 30],
  [32, 21, 26, 8, 35, 9, 11, 14, 12, 38],
  [21, 14, 10, 35, 12, 20, 27, 16, 36, 14],
  [16, 8, 16, 42, 30, 11, 13, 9, 37, 30],
];

export const workers = candidateCosts.map((costs, index) => ({ id: `COL-${31 + index}`, costs }));

function hungarian(costs: number[][]) {
  const rows = costs.length;
  const columns = costs[0].length;
  const rowPrice = Array<number>(rows + 1).fill(0);
  const columnPrice = Array<number>(columns + 1).fill(0);
  const matched = Array<number>(columns + 1).fill(0);
  const predecessor = Array<number>(columns + 1).fill(0);

  for (let row = 1; row <= rows; row++) {
    matched[0] = row;
    const minimum = Array<number>(columns + 1).fill(Infinity);
    const visited = Array<boolean>(columns + 1).fill(false);
    let column = 0;
    do {
      visited[column] = true;
      const activeRow = matched[column];
      let delta = Infinity;
      let next = 0;
      for (let candidate = 1; candidate <= columns; candidate++) {
        if (visited[candidate]) continue;
        const cost = costs[activeRow - 1][candidate - 1] - rowPrice[activeRow] - columnPrice[candidate];
        if (cost < minimum[candidate]) {
          minimum[candidate] = cost;
          predecessor[candidate] = column;
        }
        if (minimum[candidate] < delta) {
          delta = minimum[candidate];
          next = candidate;
        }
      }
      for (let candidate = 0; candidate <= columns; candidate++) {
        if (visited[candidate]) {
          rowPrice[matched[candidate]] += delta;
          columnPrice[candidate] -= delta;
        } else {
          minimum[candidate] -= delta;
        }
      }
      column = next;
    } while (matched[column] !== 0);
    do {
      const previous = predecessor[column];
      matched[column] = matched[previous];
      column = previous;
    } while (column !== 0);
  }

  const result = Array<number>(rows).fill(-1);
  for (let column = 1; column <= columns; column++) {
    if (matched[column]) result[matched[column] - 1] = column - 1;
  }
  return result;
}

export type Assignment = { worker: string; branch: string; minutes: number };

export function assignStaff(branches: Branch[], available: string[]): Assignment[] {
  const included = workers.filter(worker => available.includes(worker.id));
  const slots = branches.flatMap((branch, index) =>
    Array.from({ length: Math.min(included.length, Math.max(0, branch.target - branch.staff)) }, () => ({ branch, index })),
  );
  if (!included.length || !slots.length) return [];
  const penalty = 1 + included.reduce((total, worker) => total + Math.max(...worker.costs), 0);
  const costs = included.map(worker => [
    ...slots.map(slot => worker.costs[slot.index]),
    ...Array<number>(included.length).fill(penalty),
  ]);
  return hungarian(costs).flatMap((column, row) =>
    column < slots.length ? [{
      worker: included[row].id,
      branch: slots[column].branch.name,
      minutes: costs[row][column],
    }] : [],
  );
}
