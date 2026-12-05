const baseUrl = 'https://54.91.251.46/api/v1';

type Token = { access_token: string; token_type: string; expires_in: number };
export type Branch = {
  id: string; code: string; name: string; address: string | null; capacity: number | null;
  source: 'simulated' | 'real';
};
export type BranchStatus = {
  branch_id: string; status: string; physical_occupancy: number | null;
  waiting_customers: number | null; customers_in_service: number | null; virtual_tickets: number | null;
  staff_present: number | null; updated_at: string | null; source: string;
};
export type CreditPrediction = {
  branch_id: string | null; id_sede: string; clientes_asignados: number; total_estimado: number;
  expected_disbursement_rate: number | null; opportunity_rank: number | null;
  share_of_opportunity?: number | null; commercial_capacity_available_visits?: number | null;
  capacity_gap_visits?: number | null; commercial_priority?: string | null;
};
export type Profile = { full_name: string; email: string; role: string };
type SensorReading = { observed_at: string; synthetic: boolean };
export type BranchOperations = {
  branch_id: string;
  yolo: (SensorReading & { people_count: number | null }) | null;
  wavetec: (SensorReading & { waiting_tickets: number | null; average_wait_seconds: number | null }) | null;
  kalman: (SensorReading & { estimated_people: number | null; warmup: boolean; health: string | null }) | null;
  pilot: { assets: [] } | null;
};
export type PredictionStatus = { status: string; verification?: string; reason?: string;
  last_success_at?: string; next_refresh_at?: string; refresh?: string };
export type Opportunity = { available: boolean; status: string; prediction_month?: string; branches: CreditPrediction[] };
export type Series<T> = { available: boolean; source?: string; series?: T[] };
export type OccupancyPoint = { time: string; state: { physical?: number; waiting?: number; serving?: number }; health?: string; warmup?: boolean };
export type QueuePoint = { time: string; payload: { waiting_tickets?: number; active_services?: number; average_wait_seconds?: number; active_desks?: number }; synthetic?: boolean };
export type Recommendation = { id: string; branch_id: string | null; kind: string; status: string; source: string; created_at: string };
type ScenarioMetrics = { served_demand: number; unserved_demand: number; transfer_cost: number };
export type Scenario = {
  status: string; reason?: string; snapshot?: { prediction_month: string };
  support_graph?: { source: string; edge_count: number };
  branches: { branch_id: string; branch_code: string; load: { expected_visits_horizon: number; gap_visits: number | null };
    simpy_baseline: { served: number; remaining_waiting: number; mean_wait_minutes: number | null } | null }[];
  excluded_branches: { branch_id?: string; id_sede?: string; reason: string }[];
  optimization: { status: string; baseline?: ScenarioMetrics; baseline_no_transfer?: ScenarioMetrics; optimized?: ScenarioMetrics;
    transfers?: { origin: string; target: string; staff: number; cost: number; travel_minutes: number }[] } | null;
};
export type BranchOperation = {
  kalman_estimated_occupancy?: number | null; kalman_source?: string | null;
  pending_tickets?: number | null; queue_source?: string | null;
  available_advisors?: number | null; advisor_source?: string | null;
  utilization?: number | null; capacity_gap_visits?: number | null; commercial_priority?: string | null;
};
type Graph = {
  source: string;
  nodes: { id: string; position: { x: number; y: number }; data: BranchOperation & {
    label: string; code: string; capacity: number | null; source: string; occupancy_synthetic: boolean;
    credit_prediction?: (CreditPrediction & { prediction_month: string; model_version: string }) | null;
  } }[];
  edges: { id: string; source: string; target: string; type: 'support' | 'recommendation';
    data: { simulated?: boolean; synthetic?: boolean } }[];
};
type Metric = { available: boolean; value: number | null; provenance: { source: string } };
export type Summary = {
  total_branches: number; simulated_branch_count: number; active_recommendations: number;
  time: string;
  metrics: Record<'occupancy' | 'pending_tickets' | 'available_advisors' | 'average_wait', Metric>;
  credit_opportunity?: {
    available: boolean; status?: string; cohort_size?: number; expected_count?: number;
    prediction_month?: string; as_of?: string; model_version?: string;
    expected_disbursement_rate?: number | null;
    branches?: CreditPrediction[];
  };
};
type StatusResult = { status: BranchStatus | null; failed: boolean };
export type NetworkData = Awaited<ReturnType<typeof loadNetwork>>;

export class ApiError extends Error {
  constructor(public status: number) {
    super(`HTTP ${status}`);
  }
}

export async function request<T>(path: string, signal: AbortSignal, token?: string, body?: object): Promise<T> {
  const headers: Record<string, string> = { Accept: 'application/json' };
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body) headers['Content-Type'] = 'application/json';
  const response = await fetch(`${baseUrl}${path}`, {
    method: body ? 'POST' : 'GET', body: body ? JSON.stringify(body) : undefined,
    headers, signal: AbortSignal.any([signal, AbortSignal.timeout(body ? 45000 : 15000)]),
    credentials: 'omit', cache: 'no-store', redirect: 'error',
  });
  if (!response.ok) throw new ApiError(response.status);
  return response.json() as Promise<T>;
}

export function errorMessage(error: unknown) {
  if (error instanceof ApiError) {
    if (error.status === 403) return 'No tienes permiso para esta operación.';
    if (error.status === 422) return 'La API rechazó los parámetros. Revisa los valores ingresados.';
    if (error.status === 429) return 'Demasiadas solicitudes. Intenta de nuevo en un momento.';
    return `No se pudo completar la solicitud (HTTP ${error.status}).`;
  }
  if (error instanceof DOMException && error.name === 'TimeoutError') return 'La API tardó demasiado en responder.';
  return 'No se pudo contactar con la API. Comprueba tu conexión e inténtalo de nuevo.';
}

export async function login(email: string, password: string, signal: AbortSignal) {
  const token = await request<Token>('/auth/login', signal, undefined, { email, password });
  if (!token.access_token || token.token_type?.toLowerCase() !== 'bearer' || !(token.expires_in > 0)) {
    throw new Error('Respuesta de inicio de sesión inválida');
  }
  return { token: token.access_token, expiresAt: Date.now() + token.expires_in * 1000 };
}

export async function loadNetwork(token: string, signal: AbortSignal) {
  const get = <T,>(path: string) => request<T>(path, signal, token);
  const directory = get<Branch[]>('/branches').then(async branches => {
    const statuses = await Promise.all(branches.map(async (branch): Promise<[string, StatusResult]> => {
      try {
        const status = await get<BranchStatus>(`/branches/${encodeURIComponent(branch.id)}/status`);
        return [branch.id, { status, failed: false }];
      } catch (error) {
        if (signal.aborted || (error instanceof ApiError && error.status === 401)) throw error;
        return [branch.id, { status: null, failed: true }];
      }
    }));
    return { branches, statuses: new Map(statuses) };
  });
  const [registry, graph, summary] = await Promise.all([directory, get<Graph>('/graph'), get<Summary>('/dashboard/summary')]);
  return { ...registry, graph, summary };
}
