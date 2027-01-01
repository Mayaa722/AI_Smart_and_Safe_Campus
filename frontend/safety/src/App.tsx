import { useCallback, useEffect, useState } from 'react';
import { ApiError, apiFetch, clearSession, getSavedUser, getToken, logoutSafety, onSessionEnded } from './api';
import { forgetPictures } from './components/Evidence';
import { setSoundOff } from './lib/alarm';
import { forgetDrafts } from './lib/drafts';
import { forgetMet } from './lib/met';
import './lib/theme';
import { ClinicPortal } from './pages/ClinicPortal';
import { SafetySignIn } from './pages/SafetySignIn';
import { SecurityPortal } from './pages/SecurityPortal';
import type { User } from './types';

export function App() {
  const [user, setUser] = useState<User | null>(() => (getToken() ? getSavedUser() : null));
  const [checking, setChecking] = useState(() => Boolean(getToken()));
  const [ended, setEnded] = useState(false);

  const leave = useCallback((sessionEnded: boolean) => {
    clearSession();
    forgetPictures();
    forgetMet();
    forgetDrafts();
    setSoundOff(false); // the next person starts with the sound on
    setEnded(sessionEnded);
    setUser(null);
  }, []);
  const expired = useCallback(() => leave(true), [leave]);

  useEffect(() => onSessionEnded(expired), [expired]);

  useEffect(() => {
    if (!getToken()) return;
    apiFetch<User>('/auth/safety/me')
      .then(setUser)
      // Only a refusal ends the session. A server that is starting again does not.
      .catch((err) => err instanceof ApiError && err.status === 403 && expired())
      .finally(() => setChecking(false));
  }, [expired]);

  if (checking) return <p className="restoring">Opening your page</p>;

  if (!user) {
    return (
      <SafetySignIn
        ended={ended}
        onSignedIn={(next) => {
          window.location.hash = '/';
          setUser(next);
        }}
      />
    );
  }

  const signOut = async () => {
    await logoutSafety();
    leave(false);
  };
  const Portal = user.role === 'CLINIC' ? ClinicPortal : SecurityPortal;
  return <Portal user={user} onSignOut={signOut} onExpired={expired} />;
}
