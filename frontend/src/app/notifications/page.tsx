'use client';

import { useCallback, useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { Bell } from 'lucide-react';
import { api, AppNotification } from '@/services/api';
import { B2Button, Eyebrow } from '@/components/brand/primitives';
import { useSignedInUser } from '@/lib/useSignedInUser';

export default function NotificationsPage() {
  const router = useRouter();
  const { user, loading } = useSignedInUser();
  const [items, setItems] = useState<AppNotification[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(() => {
    api.getNotifications().then((r) => setItems(r.items)).catch(() => setError('Notifications could not be loaded.'));
  }, []);
  useEffect(() => { if (user) load(); }, [user, load]);

  const open = async (n: AppNotification) => {
    if (!n.read) { try { await api.markNotificationRead(n.notification_id); } catch { /* still navigate */ } }
    if (n.link) router.push(n.link); else load();
  };

  if (!loading && !user) {
    return <div className="b2-container b2-empty" style={{ paddingTop: 96 }}><h1 className="b2-display b2-d2">Log in to see notifications.</h1><B2Button href="/login">Log in</B2Button></div>;
  }
  const unread = (items || []).filter((n) => !n.read).length;
  return (
    <div className="b2-page">
      <header className="b2-container b2-pagehead">
        <Eyebrow>Notifications</Eyebrow>
        <h1 className="b2-display b2-d2 mt-4">Notifications</h1>
        {unread > 0 && <B2Button variant="ghost" size="sm" onClick={async () => { await api.markAllNotificationsRead(); load(); }}>Mark all as read</B2Button>}
      </header>
      <section className="b2-container b2-notes">
        {error && <div className="b2-alert" role="alert"><span>{error}</span></div>}
        {items === null ? <p role="status">Loading…</p> : items.length === 0 ? <p className="b2-body">No notifications yet.</p> : (
          <ul>
            {items.map((n) => (
              <li key={n.notification_id}>
                <button className="b2-note" data-unread={!n.read || undefined} onClick={() => open(n)}>
                  <Bell size={16} aria-hidden="true" />
                  <span><b>{n.title}</b><span>{n.body}</span><span className="b2-label">{new Date(n.created_at.endsWith('Z') || n.created_at.includes('+') ? n.created_at : n.created_at + 'Z').toLocaleString()}</span></span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
