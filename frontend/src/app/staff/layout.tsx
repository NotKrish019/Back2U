"use client";

import { AuthProvider, useAuth } from '@/lib/firebase/AuthContext';
import { useRouter } from 'next/navigation';
import { useEffect } from 'react';
import { usePathname } from 'next/navigation';
import { B2Button, Eyebrow } from '@/components/brand/primitives';
import './staff.css';

// useAuth() only works under an AuthProvider. The root layout no longer mounts one (it was
// dropped in the c3ccb53 restructure), so the staff area provides its own; without it
// `loading` stayed true forever and staff saw "Verifying credentials..." indefinitely.
export default function AdminLayout({ children }: { children: React.ReactNode }) {
  return (
    <AuthProvider>
      <AdminGate>{children}</AdminGate>
    </AuthProvider>
  );
}

function AdminGate({ children }: { children: React.ReactNode }) {
  const { user, loading, isAdmin } = useAuth();
  const router = useRouter();
  const pathname = usePathname();

  useEffect(() => {
    // Test mode bypass for Playwright
    if (typeof window !== 'undefined' && window.localStorage.getItem('TEST_MODE') === 'true') {
      return;
    }

    if (!loading) {
      if (!user && pathname !== '/staff/login') {
        router.push('/staff/login');
      }
    }
  }, [user, loading, router, pathname]);

  // For testing bypass
  const isTestMode = typeof window !== 'undefined' && window.localStorage.getItem('TEST_MODE') === 'true';

  if (loading && !isTestMode) {
    return (
      <div className="st-gate" aria-busy="true">
        <div className="st-gate__inner">
          <span className="b2-spinner" style={{ width: 22, height: 22 }} />
          <span className="b2-label">Verifying credentials</span>
        </div>
      </div>
    );
  }

  if (pathname === '/staff/login') {
    return <>{children}</>;
  }

  if (!isAdmin && !isTestMode) {
    return (
      <div className="st-gate">
        <div className="st-gate__inner">
          <Eyebrow>Access denied</Eyebrow>
          <h1 className="b2-display b2-d2">Staff <em>only.</em></h1>
          <p>This account isn&rsquo;t on the front-desk staff list, so the operations dashboard stays closed.</p>
          <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', justifyContent: 'center' }}>
            <B2Button href="/" variant="ghost" size="sm">Back to Back2U</B2Button>
            <B2Button href="/staff/login" size="sm">Use a staff account</B2Button>
          </div>
        </div>
      </div>
    );
  }

  return <>{children}</>;
}
