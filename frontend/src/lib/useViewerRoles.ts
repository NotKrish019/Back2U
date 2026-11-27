'use client';

import { useEffect, useState } from 'react';
import { onAuthStateChanged } from 'firebase/auth';
import { auth } from '@/lib/firebase/config';
import { custodyApi as api } from '@/services/custodyApi';
import { NO_ROLES, ViewerRoles, rolesFromProfile } from '@/lib/custody';

/**
 * The signed-in viewer's server-side roles (GET /users/me), for deciding what to render.
 * Never read from browser storage; every endpoint checks the role again on the server.
 */
export function useViewerRoles(): { roles: ViewerRoles; loading: boolean } {
  const [roles, setRoles] = useState<ViewerRoles>(NO_ROLES);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    const unsubscribe = onAuthStateChanged(auth, async (signedInUser) => {
      if (!signedInUser) {
        if (!cancelled) { setRoles(NO_ROLES); setLoading(false); }
        return;
      }
      try {
        const profile = await api.getMe();
        if (!cancelled) setRoles(rolesFromProfile(profile));
      } catch {
        // signed in with Firebase but the API refused or is down: no extra roles
        if (!cancelled) setRoles({ ...NO_ROLES, signedIn: true });
      } finally {
        if (!cancelled) setLoading(false);
      }
    });
    return () => { cancelled = true; unsubscribe(); };
  }, []);

  return { roles, loading };
}
