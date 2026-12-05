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
  branch_id: string; id_sede: string; clientes_asignados: number; total_estimado: number;
  expected_disbursement_rate: number | null; opportunity_rank: number | null;
};
type Graph = {
  source: string;
  nodes: { id: string; position: { x: number; y: number }; data: {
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
  };
};
type StatusResult = { status: BranchStatus | null; failed: boolean };
export type NetworkData = Awaited<ReturnType<typeof loadNetwork>>;

export class ApiError extends Error {
  constructor(public status: number) {
    super(`HTTP ${status}`);
  }
}

async function request<T>(path: string, signal: AbortSignal, token?: string, body?: object): Promise<T> {
  const headers: Record<string, string> = { Accept: 'application/json' };
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body) headers['Content-Type'] = 'application/json';
  const response = await fetch(`${baseUrl}${path}`, {
    method: body ? 'POST' : 'GET', body: body ? JSON.stringify(body) : undefined,
    headers, signal, credentials: 'omit', cache: 'no-store', redirect: 'error',
  });
  if (!response.ok) throw new ApiError(response.status);
  return response.json() as Promise<T>;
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
