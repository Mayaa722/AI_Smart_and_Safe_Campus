import { useEffect, useState } from 'react';
import { apiFetch, clearSession, getSavedUser, getToken } from './api';
import { ClinicPortal } from './pages/ClinicPortal';
import { SafetySignIn } from './pages/SafetySignIn';
import { SecurityPortal } from './pages/SecurityPortal';
import type { User } from './types';

export function App() {
  const [user, setUser] = useState<User | null>(getSavedUser);
  const [checking, setChecking] = useState<boolean>(Boolean(getToken()));

  useEffect(() => {
    if (!getToken()) {
      setChecking(false);
      return;
    }
    apiFetch<User>('/auth/safety/me')
      .then((u) => setUser(u))
      .catch(() => {
        clearSession();
        setUser(null);
      })
      .finally(() => setChecking(false));
  }, []);

  if (checking) {
    return (
      <div style={{ minHeight: '100vh', display: 'grid', placeItems: 'center', color: '#94a3b8' }}>
        Restoring Safety session…
      </div>
    );
  }

  if (!user) {
    return <SafetySignIn onSignedIn={setUser} />;
  }

  const handleSignedOut = () => {
    clearSession();
    setUser(null);
  };

  if (user.role === 'CLINIC') {
    return <ClinicPortal user={user} onSignedOut={handleSignedOut} />;
  }
  return <SecurityPortal user={user} onSignedOut={handleSignedOut} />;
}
