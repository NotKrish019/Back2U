'use client';

import { useEffect, useState } from 'react';
import { onAuthStateChanged, User } from 'firebase/auth';
import { auth } from '@/lib/firebase/config';

/**
 * The Firebase-signed-in user, for pages outside the staff area. (The AuthContext hook only
 * works under an <AuthProvider>, which only app/staff/layout.tsx mounts; elsewhere it would stay
 * "loading" forever.) ``loading`` is true until Firebase has restored the session.
 */
export function useSignedInUser(): { user: User | null; loading: boolean } {
  const [user, setUser] = useState<User | null>(auth.currentUser);
  const [loading, setLoading] = useState(true);
  useEffect(() => onAuthStateChanged(auth, (u) => { setUser(u); setLoading(false); }), []);
  return { user, loading };
}
