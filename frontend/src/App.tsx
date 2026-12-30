import { useCallback, useEffect, useState } from 'react';
import AuthPages from './AuthPages';
import ManufacturerWorkspace from './ManufacturerWorkspace';
import { api, ApiError } from './api';
import type { AuthUser } from './types';

export type ToastType = 'success' | 'error' | 'info';
type ToastState = { id: number; message: string; type: ToastType } | null;

export default function App() {
  const [authLoading, setAuthLoading] = useState(true);
  const [startupError, setStartupError] = useState('');
  const [user, setUser] = useState<AuthUser | null>(null);
  const [toast, setToast] = useState<ToastState>(null);

  const notify = useCallback((message: string, type: ToastType = 'info') => {
    setToast({ id: Date.now(), message, type });
  }, []);

  useEffect(() => {
    if (!toast) return;
    const timer = window.setTimeout(() => setToast(null), 4500);
    return () => window.clearTimeout(timer);
  }, [toast]);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      for (let attempt = 0; attempt < 3; attempt += 1) {
        try {
          const response = await api.get<{ user: AuthUser }>('/api/v1/auth/me');
          if (!cancelled) {
            setUser(response.data.user);
            setStartupError('');
          }
          break;
        } catch (reason) {
          if (reason instanceof ApiError && reason.status === 401) break;
          if (attempt < 2) {
            await new Promise((resolve) => setTimeout(resolve, 1200));
            continue;
          }
          if (!cancelled) {
            setStartupError(reason instanceof Error ? reason.message : 'Could not reach the server. Please try again.');
          }
        }
      }
      if (!cancelled) setAuthLoading(false);
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  async function signOut() {
    try {
      await api.post('/api/v1/auth/logout');
    } catch {
      // Clear client session state even if network call fails.
    } finally {
      setUser(null);
      notify('Logged out successfully.', 'info');
    }
  }

  return (
    <>
      {toast && (
        <div
          key={toast.id}
          className={`app-toast app-toast-${toast.type}`}
          role={toast.type === 'error' ? 'alert' : 'status'}
          aria-live="polite"
        >
          <span className="app-toast-icon">
            {toast.type === 'success' ? '✓' : toast.type === 'error' ? '!' : 'i'}
          </span>
          <span className="app-toast-text">{toast.message}</span>
          <button
            type="button"
            className="app-toast-close"
            aria-label="Dismiss notification"
            onClick={() => setToast(null)}
          >
            ×
          </button>
        </div>
      )}

      {authLoading ? (
        <main className="auth-page">
          <div className="auth-loading">Loading your workspace…</div>
        </main>
      ) : !user ? (
        <AuthPages
          startupError={startupError}
          onNotify={notify}
          onAuthenticated={(authenticatedUser) => {
            setStartupError('');
            setUser(authenticatedUser);
            notify(`Login successful! Welcome back, ${authenticatedUser.full_name}.`, 'success');
          }}
        />
      ) : (
        <ManufacturerWorkspace user={user} onSignOut={() => void signOut()} onNotify={notify} />
      )}
    </>
  );
}
