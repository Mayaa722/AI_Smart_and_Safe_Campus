import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError, apiFetch, clearSession, getSavedUser, getToken, logoutSafety, onSessionEnded } from './api';
import { forgetPictures } from './components/Evidence';
import { forgetDrafts } from './lib/drafts';
import { forgetMet } from './lib/met';
import './lib/theme';
import { ClinicPortal } from './pages/ClinicPortal';
import { SecurityPortal } from './pages/SecurityPortal';
import type { User } from './types';

// One sign-in page for all of Nexora: the campus website, at the start of the same address
const SIGN_IN = '/';
const SESSION_ENDED_KEY = 'nx-session-ended';

export function App() {
  const [user, setUser] = useState<User | null>(() => (getToken() ? getSavedUser() : null));
  const [checking, setChecking] = useState(() => Boolean(getToken()));

  const signingOut = useRef(false);

  const leave = useCallback((sessionEnded: boolean) => {
    clearSession();
    forgetPictures();
    forgetMet();
    forgetDrafts();
    if (sessionEnded) sessionStorage.setItem(SESSION_ENDED_KEY, '1'); // the sign-in page says it
    setUser(null);
  }, []);
  // a request that was still running while somebody signed out is refused too: that is no ended session
  const expired = useCallback(() => leave(!signingOut.current), [leave]);

  useEffect(() => onSessionEnded(expired), [expired]);

  useEffect(() => {
    if (!getToken()) return;
    apiFetch<User>('/auth/safety/me')
      .then(setUser)
      // Only a refusal ends the session. A server that is starting again does not.
      .catch((err) => err instanceof ApiError && err.status === 403 && expired())
      .finally(() => setChecking(false));
  }, [expired]);

  useEffect(() => {
    if (!user) window.location.replace(SIGN_IN);
  }, [user]);

  if (checking || !user) return <p className="restoring">Opening your page</p>;

  const signOut = async () => {
    signingOut.current = true;
    await logoutSafety();
    leave(false);
  };
  const Portal = user.role === 'CLINIC' ? ClinicPortal : SecurityPortal;
  return <Portal user={user} onSignOut={signOut} onExpired={expired} />;
}
