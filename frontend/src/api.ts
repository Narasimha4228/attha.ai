export type ApiEnvelope<T = unknown> = {
  success: boolean;
  data: T;
  meta?: { total?: number; page?: number; limit?: number; requestId?: string; timestamp?: string };
  error?: { code?: string; message?: string; details?: unknown[] };
};

export class ApiError extends Error {
  status: number;
  code?: string;
  details?: unknown[];

  constructor(status: number, message: string, code?: string, details?: unknown[]) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

async function parseResponse(response: Response): Promise<ApiEnvelope> {
  const body = await response.json().catch(() => null);
  if (!response.ok) {
    const details = Array.isArray(body?.error?.details) ? body.error.details : [];
    const fallbackMessage = details.length > 0 && typeof details[0]?.msg === 'string'
      ? `${details[0].msg}`
      : 'The request could not be completed';
    throw new ApiError(
      response.status,
      body?.error?.message ?? fallbackMessage,
      body?.error?.code,
      details,
    );
  }
  return body as ApiEnvelope;
}

async function send(path: string, init: RequestInit = {}, retry = true): Promise<ApiEnvelope> {
  const headers = new Headers(init.headers);
  if (init.body && !(init.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }

  const response = await fetch(path, {
    ...init,
    headers,
    credentials: 'include',
    signal: init.signal ?? AbortSignal.timeout(12000),
  });

  if (response.status === 401 && retry && !path.startsWith('/api/v1/auth/')) {
    const refreshed = await fetch('/api/v1/auth/refresh', {
      method: 'POST',
      credentials: 'include',
    }).catch(() => null);
    if (refreshed?.ok) return send(path, init, false);
  }
  return parseResponse(response);
}

export const api = {
  get<T = unknown>(path: string): Promise<ApiEnvelope<T>> {
    return send(path, { method: 'GET' }) as Promise<ApiEnvelope<T>>;
  },
  post<T = unknown>(path: string, body?: unknown, extraHeaders?: Record<string, string>): Promise<ApiEnvelope<T>> {
    return send(path, {
      method: 'POST',
      headers: extraHeaders,
      body: body === undefined ? undefined : JSON.stringify(body),
    }) as Promise<ApiEnvelope<T>>;
  },
  patch<T = unknown>(path: string, body: unknown): Promise<ApiEnvelope<T>> {
    return send(path, { method: 'PATCH', body: JSON.stringify(body) }) as Promise<ApiEnvelope<T>>;
  },
  delete<T = unknown>(path: string): Promise<ApiEnvelope<T>> {
    return send(path, { method: 'DELETE' }) as Promise<ApiEnvelope<T>>;
  },
  upload<T = unknown>(path: string, form: FormData): Promise<ApiEnvelope<T>> {
    return send(path, { method: 'POST', body: form }) as Promise<ApiEnvelope<T>>;
  },
};

export function formatPaise(value: unknown): string {
  const num = Number(value);
  if (!Number.isFinite(num)) return '—';
  return new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 2 }).format(num / 100);
}

export function formatDate(value: unknown): string {
  if (!value || typeof value !== 'string') return '—';
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return value;
  return d.toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: 'numeric' });
}
