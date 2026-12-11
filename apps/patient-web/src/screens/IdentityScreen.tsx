"use client";
import { useEffect, useState, type FormEvent } from "react";
import { Button, InlineError, TextField } from "@onvizit/ui";
import { tr } from "@/i18n/tr";
import { api } from "@/lib/api";
import type { BoothContext, LanguageInfo } from "@/lib/schemas";
import { toLang } from "@/i18n";
import { LanguageSelect, ScreenHead, Shell } from "@/components/Shell";
import { DepartmentPicker, type PickerCopy } from "@/components/DepartmentPicker";
import { errorText } from "@/booth/errors";
import { resetBooth } from "@/lib/reset";

/** Protocol numbers are digits only; spaces (as read off a printout) are stripped. */
export function normalizeProtocolNo(raw: string): string {
  return raw.replace(/[\s\u00a0]/g, "");
}

/** What the booth offers when the language list cannot be loaded (older api): Turkish only. */
export const TURKISH_ONLY: LanguageInfo[] = [{ code: "tr", name: "Türkçe", dir: "ltr", reviewed: true }];

/** Enabled languages the client also has a dictionary for, in api order; Turkish always available. */
export function usableLanguages(list: readonly LanguageInfo[]): LanguageInfo[] {
  const known = list.filter((l) => toLang(l.code) === l.code);
  return known.some((l) => l.code === "tr") ? known : [...TURKISH_ONLY, ...known];
}

/** The department picker on the staff screen: Turkish, like the rest of it. */
const DEPT_COPY: PickerCopy = {
  list: tr.identity.department,
  search: tr.identity.departmentSearch,
  none: tr.identity.departmentNone,
  clear: tr.identity.departmentClear,
  count: tr.identity.departmentCount,
};

/**
 * P2 Kimlik — staff enters the patient's identifiers, picks the patient's language and, optionally, the
 * booked department (the patient then only confirms it), and starts one session.
 */
export default function IdentityScreen({ booth, onStarted }: { booth: BoothContext; onStarted: (sessionId: string) => void }) {
  const [form, setForm] = useState({ first_name: "", last_name: "", protocol_no: "" });
  const [touched, setTouched] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [languages, setLanguages] = useState<LanguageInfo[]>(TURKISH_ONLY);
  const [language, setLanguage] = useState("tr");
  const [booked, setBooked] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    api.languages().then(
      (list) => live && setLanguages(usableLanguages(list)),
      () => undefined, // stays Turkish only
    );
    return () => {
      live = false;
    };
  }, []);

  const missing = (k: keyof typeof form) => (touched && !form[k].trim() ? tr.identity.required : null);
  const protocol = normalizeProtocolNo(form.protocol_no);
  const protocolError = missing("protocol_no") ?? (protocol && !/^\d+$/.test(protocol) ? tr.identity.protocolDigits : null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setTouched(true);
    if (!form.first_name.trim() || !form.last_name.trim() || !/^\d+$/.test(protocol)) return;
    setBusy(true);
    setError(null);
    try {
      const res = await api.startSession({
        first_name: form.first_name.trim(),
        last_name: form.last_name.trim(),
        protocol_no: protocol,
        language: toLang(language),
        booked_department: booked,
      });
      onStarted(res.session_id);
    } catch (err) {
      setError(errorText(err));
      setBusy(false);
    }
  }

  return (
    <Shell>
      <form className="pw-panel" onSubmit={submit} noValidate aria-labelledby="identity-title">
        <ScreenHead meta={tr.identity.staffGreeting(booth.staff?.display_name ?? "")} title={tr.identity.title} id="identity-title" />
        <div className="pw-form-card glass-thick">
          <div className="pw-grid-2">
            <TextField
              label={tr.identity.firstName}
              autoComplete="off"
              autoCapitalize="words"
              value={form.first_name}
              size="lg"
              error={missing("first_name")}
              onChange={(e) => setForm({ ...form, first_name: e.target.value })}
            />
            <TextField
              label={tr.identity.lastName}
              autoComplete="off"
              autoCapitalize="words"
              value={form.last_name}
              size="lg"
              error={missing("last_name")}
              onChange={(e) => setForm({ ...form, last_name: e.target.value })}
            />
          </div>
          <TextField
            label={tr.identity.protocolNo}
            autoComplete="off"
            inputMode="numeric"
            pattern="[0-9 ]*"
            size="lg"
            value={form.protocol_no}
            error={protocolError}
            onChange={(e) => setForm({ ...form, protocol_no: e.target.value })}
          />
          <div className="pw-langfield">
            <span className="ov-field__label" id="patient-lang-label">
              {tr.identity.language}
            </span>
            <LanguageSelect
              languages={languages}
              value={language}
              onChange={setLanguage}
              label={tr.identity.language}
              labelledBy="patient-lang-label"
              draftLabel={tr.identity.draft}
            />
          </div>
        </div>
        {booth.departments.length > 0 ? (
          <section className="pw-form-card glass-thick pw-deptfield" aria-labelledby="booked-dept-label" aria-describedby="booked-dept-hint">
            <div className="pw-deptfield__head">
              <h2 className="ov-field__label pw-deptfield__title" id="booked-dept-label">
                {tr.identity.department}
              </h2>
              {booked ? (
                <button type="button" className="pw-chip pw-chip--quiet pw-deptfield__unset" onClick={() => setBooked(null)}>
                  {tr.identity.departmentUnset}
                </button>
              ) : null}
            </div>
            <p className="pw-deptfield__hint" id="booked-dept-hint">
              {tr.identity.departmentHint}
            </p>
            <DepartmentPicker
              departments={booth.departments}
              lang="tr"
              value={booked}
              labelledBy="booked-dept-label"
              copy={DEPT_COPY}
              onPick={(d) => setBooked(d.code)}
            />
          </section>
        ) : null}
        <p className="pw-notice pw-notice--info">{tr.identity.handOverNote}</p>
        {error ? <InlineError title={error} /> : null}
        <div className="pw-actions pw-actionbar glass-pill">
          <Button type="button" variant="ghost" size="lg" onClick={() => void resetBooth()}>
            {tr.identity.signOut}
          </Button>
          <Button type="submit" variant="primary" size="booth" loading={busy}>
            {busy ? tr.identity.starting : tr.identity.start}
          </Button>
        </div>
      </form>
    </Shell>
  );
}
