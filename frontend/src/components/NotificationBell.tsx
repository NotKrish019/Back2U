'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { useEffect, useState } from 'react';
import { Bell } from 'lucide-react';
import { api } from '@/services/api';
import { useSignedInUser } from '@/lib/useSignedInUser';

/** Unread-notification count for the signed-in user (refreshes every minute and on navigation). */
export default function NotificationBell() {
  const { user } = useSignedInUser();
  const pathname = usePathname();
  const [unread, setUnread] = useState(0);
  useEffect(() => {
    if (!user) { setUnread(0); return; }
    let alive = true;
    const tick = () => api.getNotifications().then((r) => { if (alive) setUnread(r.unread); }).catch(() => {});
    tick();
    const t = window.setInterval(tick, 60_000);
    return () => { alive = false; window.clearInterval(t); };
  }, [user, pathname]);
  if (!user) return null;
  return (
    <Link href="/notifications" className="b2-bell" aria-label={unread ? `Notifications, ${unread} unread` : 'Notifications'}>
      <Bell size={18} />
      {unread > 0 && <span className="b2-bell__n b2-num">{unread > 9 ? '9+' : unread}</span>}
    </Link>
  );
}
