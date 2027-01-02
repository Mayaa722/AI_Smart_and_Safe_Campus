import { useCallback, useEffect, useState } from 'react';
import { apiFetch, clearSession, getSavedUser, getToken, isSafetyStaff, openSafety, signedInToSafety } from './api';
import { usePrefs } from './nexora/prefs';
import { ProfessorApp } from './nexora/professor/ProfessorApp';
import { SESSION_ENDED_KEY, SignIn } from './nexora/SignIn';
import { StudentApp } from './nexora/student/StudentApp';
import { TherapistPortal } from './pages/TherapistPortal';
import type { User } from './types';

export function App() {
  const { adopt, t, theme } = usePrefs();
  const [user, setUser] = useState<User | null>(getSavedUser);
  const [checking, setChecking] = useState<boolean>(Boolean(getToken()));
  const [leaving, setLeaving] = useState(() => !getToken() && signedInToSafety());

  useEffect(() => {
    if (leaving) openSafety(); // Security and Clinic have their own website at /safety/
  }, [leaving]);

  useEffect(() => {
    if (!getToken()) {
      setChecking(false);
      return;
    }
    apiFetch<User>('/auth/campus/me')
      .then((u) => {
        setUser(u);
        adopt(u);
      })
      .catch(() => {
        // the saved session is no longer accepted
        sessionStorage.setItem(SESSION_ENDED_KEY, '1');
        clearSession();
        setUser(null);
      })
      .finally(() => setChecking(false));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const signedIn = (u: User) => {
    if (isSafetyStaff(u)) return setLeaving(true);
    adopt(u);
    window.location.hash = '#/home';
    setUser(u);
  };
  const signedOut = useCallback(() => {
    clearSession();
    window.location.hash = '';
    setUser(null);
  }, []);

  if (checking || leaving) {
    return (
      <div className="nx" data-theme={theme} style={{ display: 'grid', placeItems: 'center' }}>
        <p className="nx-muted" role="status">{t('Loading…')}</p>
      </div>
    );
  }
  if (!user) return <SignIn onSignedIn={signedIn} />;
  if (user.role === 'PROFESSOR') return <ProfessorApp user={user} onSignedOut={signedOut} />;
  if (user.role === 'THERAPIST') return <TherapistPortal user={user} onSignedOut={signedOut} />;
  return <StudentApp user={user} onSignedOut={signedOut} />;
}
