import type {
  AnalysisResponse,
  ApiErrorPayload,
  HealthResponse,
  ModelsMetricsResponse,
  MonitoringSummaryResponse,
  SimulatorGrade,
  SimulatorOption,
  SimulatorProgress,
  SimulatorScenario,
} from '../types/api';

export const API_BASE = ((import.meta.env.VITE_API_BASE_URL as string | undefined) || '/api/v1').replace(/\/+$/, '');
const BASE = API_BASE;

function getDeviceKey(): string {
  const storageKey = 'pg_device_key';
  try {
    let key = localStorage.getItem(storageKey);
    if (!key || key.length < 12) {
      const rand =
        typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
          ? crypto.randomUUID().replace(/-/g, '')
          : `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 12)}`;
      key = `dev_${rand.slice(0, 24)}`;
      localStorage.setItem(storageKey, key);
    }
    return key;
  } catch {
    return 'dev_ephemeral_session';
  }
}

export class ApiError extends Error {
  code: string;
  field?: string | null;
  status: number;
  retryable: boolean;

  constructor(status: number, code: string, message: string, field?: string | null, retryable = false) {
    super(message);
    this.status = status;
    this.code = code;
    this.field = field;
    this.retryable = retryable;
  }
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  if (!headers.has('X-Device-Key')) {
    headers.set('X-Device-Key', getDeviceKey());
  }
  let res: Response;
  try {
    res = await fetch(`${BASE}${path}`, { ...init, headers });
  } catch {
    throw new ApiError(0, 'NETWORK_ERROR', 'Could not reach the PhishGuard API server. Make sure the backend is running.', null, true);
  }
  const contentType = res.headers.get('content-type') || '';
  const text = await res.text();
  let data: unknown = null;
  if (text && contentType.includes('application/json')) {
    try {
      data = JSON.parse(text);
    } catch {
      throw new ApiError(res.status, 'BAD_RESPONSE', 'Server returned invalid JSON.', null, true);
    }
  } else if (text && text.trim().startsWith('<')) {
    throw new ApiError(
      res.status,
      'API_NOT_CONNECTED',
      'Cannot reach the PhishGuard ML backend at /api/v1. Deploy using the root Dockerfile (single-service) or set VITE_API_BASE_URL to your running FastAPI URL.',
      null,
      false,
    );
  } else if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      throw new ApiError(res.status, 'BAD_RESPONSE', 'Server returned an unexpected response.', null, true);
    }
  }
  if (!res.ok) {
    const err = (data as ApiErrorPayload)?.error;
    throw new ApiError(
      res.status,
      err?.code ?? 'REQUEST_FAILED',
      err?.message ?? 'The request could not be completed.',
      err?.field,
      err?.retryable ?? false,
    );
  }
  return data as T;
}

export const api = {
  health: () => requestJson<HealthResponse>('/health'),

  analyzeUrl: (payload: { url: string; include_reputation: boolean; save_history: boolean }) =>
    requestJson<AnalysisResponse>('/analyze/url', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  analyzeMessage: (payload: {
    text: string;
    extract_urls: boolean;
    include_reputation: boolean;
    save_history: boolean;
  }) =>
    requestJson<AnalysisResponse>('/analyze/message', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  analyzeScreenshot: (formData: FormData) =>
    requestJson<AnalysisResponse>('/analyze/screenshot', {
      method: 'POST',
      body: formData,
    }),

  analyzeCombined: (payload: {
    message_text?: string;
    urls: string[];
    extract_urls_from_message: boolean;
    ocr_origin: boolean;
    include_reputation: boolean;
    save_history: boolean;
  }) =>
    requestJson<AnalysisResponse>('/analyze/combined', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  listScenarios: () =>
    requestJson<{
      scenarios: SimulatorScenario[];
      signal_options: SimulatorOption[];
      action_options: SimulatorOption[];
      note: string;
    }>('/simulator/scenarios'),

  submitAttempt: (payload: {
    scenario_id: string;
    selected_signals: string[];
    selected_action: string;
    session_key?: string;
    save_progress: boolean;
  }) =>
    requestJson<{ result: SimulatorGrade; progress: SimulatorProgress | null }>('/simulator/attempts', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  getSimulatorProgress: (sessionKey: string) =>
    requestJson<{ progress: SimulatorProgress }>(`/simulator/progress?session_key=${encodeURIComponent(sessionKey)}`),

  monitoringSummary: () => requestJson<MonitoringSummaryResponse>('/monitoring/summary'),

  simulateDrift: (shiftType: 'long_urls_with_symbols' | 'short_urgent_messages' | 'reset') =>
    requestJson<{ action: string; shift_type?: string; removed_rows?: number }>('/monitoring/simulate-drift', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ shift_type: shiftType }),
    }),

  modelsMetrics: () => requestJson<ModelsMetricsResponse>('/models/metrics'),

  listHistory: (limit = 100) =>
    requestJson<{
      total: number;
      items: Array<{
        request_id: string;
        input_type: 'url' | 'message' | 'screenshot' | 'combined';
        safe_summary: string;
        created_at: string;
        risk_category: 'LOW' | 'MEDIUM' | 'HIGH';
        status: 'completed' | 'partial';
        model_versions: Record<string, string | null>;
        policy_version: string;
        evidence_preview: Array<{
          source_module: string;
          finding_code: string;
          safe_summary: string;
          attribution_ref?: string;
        }>;
      }>;
    }>(`/history?limit=${limit}`),

  clearHistory: () => requestJson<{ deleted_count: number }>('/history', { method: 'DELETE' }),

  deleteHistoryItem: (requestId: string) =>
    requestJson<{ deleted_request_id: string }>(`/history/${encodeURIComponent(requestId)}`, { method: 'DELETE' }),
};
