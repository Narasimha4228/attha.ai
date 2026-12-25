import { useEffect, useState } from 'react';
import AuthPages from './AuthPages';
import ManufacturerWorkspace from './ManufacturerWorkspace';
import { api, ApiError } from './api';
import type { AuthUser } from './types';

export default function App() {
  const [authLoading, setAuthLoading] = useState(true);
  const [startupError, setStartupError] = useState('');
  const [user, setUser] = useState<AuthUser | null>(null);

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
            setStartupError(reason instanceof Error ? reason.message : 'Could not reach the API. Check that the backend is running.');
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
    }
  }

  if (authLoading) {
    return (
      <main className="auth-page">
        <div className="auth-loading">Loading your workspace…</div>
      </main>
    );
  }

  if (!user) {
    return (
      <AuthPages
        startupError={startupError}
        onAuthenticated={(authenticatedUser) => {
          setStartupError('');
          setUser(authenticatedUser);
        }}
      />
    );
  }

  return <ManufacturerWorkspace user={user} onSignOut={() => void signOut()} />;
}
