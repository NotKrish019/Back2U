'use client';

import { useState } from 'react';
import Link from 'next/link';
import { AlertCircle, ArrowRight, Check, ShieldCheck } from 'lucide-react';
import { custodyApi as api } from '@/services/custodyApi';
import PhotoDrop from '@/components/upload/PhotoDrop';
import { B2Button, Eyebrow, prettyName } from '@/components/brand/primitives';
import { CAMPUS_CATEGORIES, CampusFormErrors, CampusFormInput, discoveredAt, validateCampusForm } from '@/lib/custody';
import { useViewerRoles } from '@/lib/useViewerRoles';
import '@/styles/custody.css';

const pad = (n: number) => String(n).padStart(2, '0');
const today = () => { const d = new Date(); return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`; };
const nowTime = () => { const d = new Date(); return `${pad(d.getHours())}:${pad(d.getMinutes())}`; };

const EMPTY: CampusFormInput = { category: '', itemName: '', description: '', location: '', date: '', time: '',
                                  custodyState: 'WITH_FINDER', office: '', note: '' };

/** "Report an item found on campus": for authorised campus employees (cleaners, security, faculty …). */
export default function CampusReportPage() {
  const { roles, loading } = useViewerRoles();
  const [form, setForm] = useState<CampusFormInput>({ ...EMPTY, date: today(), time: nowTime() });
  const [image, setImage] = useState('');
  const [errors, setErrors] = useState<CampusFormErrors>({});
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [doneId, setDoneId] = useState<string | null>(null);
  const set = (k: keyof CampusFormInput, v: string) => { setForm((f) => ({ ...f, [k]: v })); setErrors((e) => ({ ...e, [k === 'date' || k === 'time' ? 'when' : k]: undefined })); };

  const submit = async () => {
    const e = validateCampusForm(form);
    setErrors(e);
    if (Object.keys(e).length) return;
    setSubmitting(true);
    setSubmitError(null);
    try {
      const report = await api.createCampusFoundReport({
        item_category: form.category,
        item_name: form.category === 'other' ? form.itemName.trim() : undefined,
        description: form.description.trim(),
        image_reference: image || undefined,
        location: form.location.trim(),
        discovered_at: discoveredAt(form)!.toISOString(),
        custody_state: form.custodyState,
        office: form.office.trim() || undefined,
        handover_note: form.note.trim() || undefined,
      });
      setDoneId(report.report_id);
      window.scrollTo({ top: 0 });
    } catch (err) {
      const msg = err instanceof Error ? err.message : '';
      setSubmitError(/not authenticated|invalid authentication/i.test(msg) ? 'Your session ended. Log in again, then submit.'
        : msg && msg.length < 240 && !/[<{]|traceback/i.test(msg) ? msg : "We couldn't submit the report right now. Please try again.");
    } finally {
      setSubmitting(false);
    }
  };

  if (loading) {
    return <div className="b2-page b2-container pt-24"><span className="b2-label">Checking your account…</span></div>;
  }
  if (!roles.signedIn || !(roles.campusStaff || roles.moderator)) {
    return (
      <div className="b2-page">
        <div className="b2-container b2-empty" style={{ paddingTop: 96 }}>
          <span className="b2-label">Campus staff only</span>
          <h1 className="b2-display b2-d2">This form is for <em>campus staff.</em></h1>
          <p className="b2-body">
            Cleaners, security, maintenance and other university employees use it once the Lost &amp; Found office has
            enabled their account. {roles.signedIn ? 'Your account is not enabled yet: ask the office.' : 'Log in with your university account first.'}
          </p>
          <div className="flex flex-wrap gap-3">
            {!roles.signedIn && <B2Button href="/login">Log in</B2Button>}
            <B2Button href="/report/found" variant="ghost">Use the standard found-item form</B2Button>
          </div>
        </div>
      </div>
    );
  }

  if (doneId) {
    return (
      <div className="b2-page">
        <div className="b2-container b2-empty" style={{ paddingTop: 96 }}>
          <span className="b2-label"><Check size={14} style={{ display: 'inline', verticalAlign: '-2px' }} /> Report filed · {doneId}</span>
          <h1 className="b2-display b2-d2">Thank you. <em>It&rsquo;s on record.</em></h1>
          <p className="b2-body">
            {form.custodyState === 'HANDED_OVER'
              ? 'You recorded that the item is with the Lost & Found office. You will see "Received" once the office confirms they have it.'
              : 'The item is recorded as still with you. When you hand it to Lost & Found, record the handover on your hand-overs page.'}
          </p>
          <div className="flex flex-wrap gap-3">
            <B2Button href="/custody" icon={<ArrowRight size={16} />}>My hand-overs</B2Button>
            <B2Button variant="ghost" onClick={() => { setDoneId(null); setImage(''); setForm({ ...EMPTY, date: today(), time: nowTime() }); }}>Report another item</B2Button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="b2-page">
      <header className="b2-container b2-pagehead">
        <Eyebrow>Campus staff · Found on campus</Eyebrow>
        <h1 className="b2-display b2-d1 mt-6">Report an item <em>found on campus.</em></h1>
        <p className="b2-lead mt-6">Record what you found, where and when, and who has it now. The photo is matched against lost reports straight away; staff verify ownership before anything is returned.</p>
      </header>

      <form className="b2-container b2-campus" onSubmit={(e) => { e.preventDefault(); submit(); }} noValidate>
        <section className="b2-campus__photo" aria-labelledby="c-photo">
          <h2 id="c-photo" className="b2-label">Photo of the item · recommended</h2>
          <PhotoDrop value={image} onChange={setImage} tall label="Photograph the item as found" hint="A clear photo helps the owner and the matching" />
        </section>

        <div className="b2-campus__fields">
          <div className="b2-field" data-invalid={errors.category ? 'true' : undefined}>
            <label className="b2-field__label" htmlFor="c-cat">What is it? <span className="b2-field__hint">Required</span></label>
            <select id="c-cat" className="b2-input" value={form.category} onChange={(e) => set('category', e.target.value)}>
              <option value="">Choose an item type</option>
              {CAMPUS_CATEGORIES.map((c) => <option key={c} value={c}>{c === 'other' ? 'Other (not listed)' : prettyName(c)}</option>)}
            </select>
            {errors.category && <span className="b2-field__error"><AlertCircle size={14} />{errors.category}</span>}
          </div>

          {form.category === 'other' && (
            <div className="b2-field" data-invalid={errors.itemName ? 'true' : undefined}>
              <label className="b2-field__label" htmlFor="c-name">Item name <span className="b2-field__hint">Required</span></label>
              <input id="c-name" className="b2-input" maxLength={80} value={form.itemName} onChange={(e) => set('itemName', e.target.value)} placeholder="e.g. Umbrella" />
              {errors.itemName && <span className="b2-field__error"><AlertCircle size={14} />{errors.itemName}</span>}
            </div>
          )}

          <div className="b2-field" data-invalid={errors.description ? 'true' : undefined}>
            <label className="b2-field__label" htmlFor="c-desc">Description <span className="b2-field__hint">Required · what you can see</span></label>
            <textarea id="c-desc" maxLength={1000} value={form.description} onChange={(e) => set('description', e.target.value)}
                      placeholder="Colour, brand, visible marks. Only what you can see; leave out anything the owner should prove." />
            {errors.description && <span className="b2-field__error"><AlertCircle size={14} />{errors.description}</span>}
          </div>

          <div className="b2-field" data-invalid={errors.location ? 'true' : undefined}>
            <label className="b2-field__label" htmlFor="c-loc">Where on campus <span className="b2-field__hint">Required</span></label>
            <input id="c-loc" className="b2-input" maxLength={160} value={form.location} onChange={(e) => set('location', e.target.value)} placeholder="e.g. Block C, 2nd-floor corridor" />
            {errors.location && <span className="b2-field__error"><AlertCircle size={14} />{errors.location}</span>}
          </div>

          <div className="b2-campus__pair">
            <div className="b2-field" data-invalid={errors.when ? 'true' : undefined}>
              <label className="b2-field__label" htmlFor="c-date">Date found <span className="b2-field__hint">Required</span></label>
              <input id="c-date" className="b2-input" type="date" max={today()} value={form.date} onChange={(e) => set('date', e.target.value)} />
            </div>
            <div className="b2-field" data-invalid={errors.when ? 'true' : undefined}>
              <label className="b2-field__label" htmlFor="c-time">Time found <span className="b2-field__hint">Required</span></label>
              <input id="c-time" className="b2-input" type="time" value={form.time} onChange={(e) => set('time', e.target.value)} />
            </div>
          </div>
          {errors.when && <span className="b2-field__error"><AlertCircle size={14} />{errors.when}</span>}

          <fieldset className="b2-field b2-campus__custody">
            <legend className="b2-field__label">Who has the item now? <span className="b2-field__hint">Required</span></legend>
            <label className="b2-campus__radio">
              <input type="radio" name="custody" checked={form.custodyState === 'WITH_FINDER'} onChange={() => set('custodyState', 'WITH_FINDER')} />
              <span><b>I still have it</b><small>You can record the handover later.</small></span>
            </label>
            <label className="b2-campus__radio">
              <input type="radio" name="custody" checked={form.custodyState === 'HANDED_OVER'} onChange={() => set('custodyState', 'HANDED_OVER')} />
              <span><b>I handed it to the Lost &amp; Found office</b><small>The office confirms receipt separately.</small></span>
            </label>
          </fieldset>

          {form.custodyState === 'HANDED_OVER' && (
            <div className="b2-field">
              <label className="b2-field__label" htmlFor="c-office">Which office or desk <span className="b2-field__hint">Optional</span></label>
              <input id="c-office" className="b2-input" maxLength={120} value={form.office} onChange={(e) => set('office', e.target.value)} placeholder="e.g. Main Lost & Found, admin block" />
            </div>
          )}

          <div className="b2-field">
            <label className="b2-field__label" htmlFor="c-note">Handover notes <span className="b2-field__hint">Optional · seen by staff only</span></label>
            <textarea id="c-note" maxLength={500} style={{ minHeight: 88 }} value={form.note} onChange={(e) => set('note', e.target.value)} placeholder="e.g. Left with the security desk at gate 2" />
          </div>

          {submitError && (
            <div className="b2-alert" role="alert"><AlertCircle size={18} /><div><b>{submitError}</b></div></div>
          )}

          <div className="b2-campus__actions">
            <B2Button type="submit" disabled={submitting} icon={submitting ? <span className="b2-spinner" /> : <ArrowRight size={16} />}>
              {submitting ? 'Submitting' : 'Submit found-item report'}
            </B2Button>
            <Link href="/custody" className="b2-link" style={{ backgroundSize: '100% 1px', width: 'fit-content' }}>My hand-overs</Link>
          </div>
          <p className="b2-detail__fine"><ShieldCheck size={14} style={{ display: 'inline', verticalAlign: '-2px', marginRight: 6 }} />
            Filing a report doesn&rsquo;t give anyone the item. Owners must prove ownership to staff first.</p>
        </div>
      </form>
    </div>
  );
}
