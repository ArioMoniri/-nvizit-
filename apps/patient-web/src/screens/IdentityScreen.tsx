"use client";
import { useState, type FormEvent } from "react";
import { Button, InlineError, TextField } from "@onvizit/ui";
import { tr } from "@/i18n/tr";
import { api } from "@/lib/api";
import type { BoothContext } from "@/lib/schemas";
import { LanguageSelect, ScreenHead, Shell } from "@/components/Shell";
import { errorText } from "@/booth/errors";
import { resetBooth } from "@/lib/reset";

/** P2 Kimlik — staff enters the patient's identifiers and starts one session. */
export default function IdentityScreen({ booth, onStarted }: { booth: BoothContext; onStarted: (sessionId: string) => void }) {
  const [form, setForm] = useState({ first_name: "", last_name: "", protocol_no: "" });
  const [touched, setTouched] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const missing = (k: keyof typeof form) => (touched && !form[k].trim() ? tr.identity.required : null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setTouched(true);
    if (!form.first_name.trim() || !form.last_name.trim() || !form.protocol_no.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const res = await api.startSession({
        first_name: form.first_name.trim(),
        last_name: form.last_name.trim(),
        protocol_no: form.protocol_no.trim(),
        language: "tr",
      });
      onStarted(res.session_id);
    } catch (err) {
      setError(errorText(err));
      setBusy(false);
    }
  }

  return (
    <Shell right={<LanguageSelect />}>
      <form className="pw-panel" onSubmit={submit} noValidate aria-labelledby="identity-title">
        <ScreenHead meta={tr.identity.staffGreeting(booth.staff?.display_name ?? "")} title={tr.identity.title} id="identity-title" />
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
          value={form.protocol_no}
          error={missing("protocol_no")}
          onChange={(e) => setForm({ ...form, protocol_no: e.target.value })}
        />
        {error ? <InlineError title={tr.common.errorGeneric} reason={error} /> : null}
        <div className="pw-actions">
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
