'use client';

import { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { AlertCircle, ArrowLeft, ArrowRight } from 'lucide-react';
import { B2Button, Eyebrow } from '@/components/brand/primitives';
import { loginWithEmail } from '@/lib/firebase/authService';
import { useAuth } from '@/lib/firebase/AuthContext';
import '../staff.css';

export default function AdminLoginPage() {
  const router = useRouter();
  const { user, loading, isAdmin } = useAuth();

  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Already signed in as staff → straight to the dashboard.
  useEffect(() => {
    if (!loading && user && isAdmin) router.push('/staff');
  }, [loading, user, isAdmin, router]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    const { user, error: authError } = await loginWithEmail(email, password);
    if (authError) {
      setError(authError);
      setSubmitting(false);
    } else if (user) {
      // The staff layout checks isAdmin and blocks non-staff accounts.
      router.push('/staff');
    }
  };

  return (
    <div className="st-auth">
      <aside className="st-auth__art">
        <span className="st-auth__grid" aria-hidden="true" />
        <span className="b2-label">Back2U · Front desk</span>
        <h2>Staff<br /><em>operations.</em></h2>
        <div className="st-auth__list">
          <span><b>01</b> Review AI-suggested matches</span>
          <span><b>02</b> Verify ownership claims</span>
          <span><b>03</b> Hand items back</span>
        </div>
      </aside>

      <section className="st-auth__form">
        <div className="st-auth__inner">
          <button className="b2-back" onClick={() => router.push('/')}><ArrowLeft size={16} />Back to home</button>
          <Eyebrow>Staff portal</Eyebrow>
          <h1 className="b2-display b2-d2">Secure <em>access.</em></h1>
          <p className="b2-body">Sign in with your staff credentials to open the operations dashboard.</p>

          {error && (
            <div className="b2-alert" role="alert" style={{ marginBottom: 0 }}>
              <AlertCircle size={18} />
              <div><b>Couldn&rsquo;t sign in.</b><span>{error}</span></div>
            </div>
          )}

          <form onSubmit={handleSubmit}>
            <label className="b2-field">
              <span className="b2-field__label">Staff email</span>
              <input className="b2-input" type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="frontdesk@university.edu" />
            </label>
            <label className="b2-field">
              <span className="b2-field__label">Password</span>
              <input className="b2-input" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} placeholder="Enter password" />
            </label>
            <B2Button type="submit" size="lg" disabled={submitting} icon={submitting ? <span className="b2-spinner" /> : <ArrowRight size={17} />}>
              {submitting ? 'Signing in…' : 'Open the operations desk'}
            </B2Button>
          </form>

          <p className="st-auth__legal">Restricted to authorised university staff. Every decision you make here is recorded.</p>
        </div>
      </section>
    </div>
  );
}
