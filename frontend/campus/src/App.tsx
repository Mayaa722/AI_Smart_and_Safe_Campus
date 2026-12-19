import { useEffect, useState } from 'react';
import { apiFetch, clearSession, getSavedUser, getToken } from './api';
import { CampusSignIn } from './pages/CampusSignIn';
import { ProfessorPortal } from './pages/ProfessorPortal';
import { StudentPortal } from './pages/StudentPortal';
import { TherapistPortal } from './pages/TherapistPortal';
import type { User } from './types';

export function App() {
  const [user, setUser] = useState<User | null>(getSavedUser);
  const [checking, setChecking] = useState<boolean>(Boolean(getToken()));

  useEffect(() => {
    if (!getToken()) {
      setChecking(false);
      return;
    }
    apiFetch<User>('/auth/campus/me')
      .then((u) => setUser(u))
      .catch(() => {
        clearSession();
        setUser(null);
      })
      .finally(() => setChecking(false));
  }, []);

  if (checking) {
    return (
      <div style={{ minHeight: '100vh', display: 'grid', placeItems: 'center', color: '#64748b' }}>
        Restoring Campus session…
      </div>
    );
  }

  if (!user) {
    return <CampusSignIn onSignedIn={setUser} />;
  }

  const handleSignedOut = () => {
    clearSession();
    setUser(null);
  };

  if (user.role === 'PROFESSOR') {
    return <ProfessorPortal user={user} onSignedOut={handleSignedOut} />;
  }
  if (user.role === 'THERAPIST') {
    return <TherapistPortal user={user} onSignedOut={handleSignedOut} />;
  }
  return <StudentPortal user={user} onSignedOut={handleSignedOut} />;
}
