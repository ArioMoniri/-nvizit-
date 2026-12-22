"use client";
import { Card, InlineError, PageHeader, Skeleton } from "@onvizit/ui";
import { useEffect, useId, useState } from "react";
import { Button, Field, Input } from "@/components/ui";
import { adminApi, isAdminApiError, type TestPatient, type TestPatientInput } from "@/lib/adminApi";
import { errorText, useI18n, type MessageKey } from "@/onprem/i18n";

/**
 * Acceptance test patients (owner decision 99), `platform_operator` only: the go-live identities the
 * owner creates at move time, each with an appointment on the day it is looked up. The booth's lookup
 * answers them from this list; their rows are marked as test. The T.C. number is typed once and shown
 * masked afterwards; the API checks its checksum and audits every change.
 */

const TEXT_FIELDS = ["label", "tc", "first_name", "last_name", "department_code", "department_name", "doctor_name"] as const;

/** The T.C. identity number rule (11 digits, no leading zero, both check digits). */
export function validTc(value: string): boolean {
  if (!/^[1-9][0-9]{10}$/.test(value)) return false;
  const d = [...value].map(Number);
  const odd = d[0]! + d[2]! + d[4]! + d[6]! + d[8]!;
  const even = d[1]! + d[3]! + d[5]! + d[7]!;
  const tenth = (((odd * 7 - even) % 10) + 10) % 10;
  const eleventh = (d.slice(0, 9).reduce((a, b) => a + b, 0) + tenth) % 10;
  return d[9] === tenth && d[10] === eleventh;
}

type Form = Record<(typeof TEXT_FIELDS)[number] | "sex" | "age_years" | "appointment_time", string>;
const EMPTY: Form = { label: "", tc: "", first_name: "", last_name: "", department_code: "", department_name: "", doctor_name: "", sex: "", age_years: "", appointment_time: "" };

function body(form: Form): TestPatientInput {
  return {
    ...Object.fromEntries(TEXT_FIELDS.map((k) => [k, form[k].trim()])),
    sex: form.sex === "F" || form.sex === "M" ? form.sex : null,
    age_years: form.age_years ? Number(form.age_years) : null,
    appointment_time: form.appointment_time || null,
  };
}

export function TestPatientsScreen() {
  const { t, lang } = useI18n();
  const ids = useId();
  const [items, setItems] = useState<TestPatient[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [form, setForm] = useState<Form>(EMPTY);
  const [busy, setBusy] = useState(false);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const ctrl = new AbortController();
    adminApi.testPatients
      .list(ctrl.signal)
      .then((r) => setItems(r.items))
      .catch((e: unknown) => {
        if ((e as { name?: string }).name === "AbortError") return;
        if (isAdminApiError(e) && e.status === 401) return;
        setError(errorText(t, lang, e));
      });
    return () => ctrl.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [attempt]);

  const run = async (action: () => Promise<unknown>) => {
    setBusy(true);
    setError(null);
    try {
      await action();
      setAttempt((n) => n + 1);
      return true;
    } catch (e) {
      setError(errorText(t, lang, e));
      return false;
    } finally {
      setBusy(false);
    }
  };

  const add = async () => {
    if (!validTc(form.tc.trim())) {
      setError(t("testPatients.badTc"));
      return;
    }
    if (await run(() => adminApi.testPatients.create(body(form)))) setForm(EMPTY);
  };

  const field = (key: keyof Form, type = "text") => (
    <Field key={key} id={`${ids}-${key}`} label={t(`testPatients.field.${key}` as MessageKey)} className={`onp-tp__${key}`}>
      <Input
        id={`${ids}-${key}`}
        type={type}
        value={form[key]}
        autoComplete="off"
        inputMode={key === "tc" || key === "age_years" ? "numeric" : undefined}
        onChange={(e) => setForm((f) => ({ ...f, [key]: e.target.value }))}
      />
    </Field>
  );

  return (
    <>
      <PageHeader className="ops-header" module="ops" title={t("testPatients.title")} />
      <div className="onp-page">
        <p className="ops-lead">{t("testPatients.intro")}</p>
        {error ? <InlineError title={t("testPatients.title")} reason={error} /> : null}
        {items === null && !error ? <Skeleton variant="card" label={t("app.loading")} /> : null}
        {items !== null && items.length === 0 ? (
          <p className="onp-notice" role="status">
            {t("testPatients.empty")}
          </p>
        ) : null}
        {items !== null && items.length > 0 ? (
          <Card as="section" className="ops-card glass-thick" aria-labelledby={`${ids}-list`}>
            <h2 className="onp-group__title" id={`${ids}-list`}>
              {t("testPatients.title")}
            </h2>
            <div className="ops-table-scroll" tabIndex={0} role="region" aria-labelledby={`${ids}-list`}>
              <table className="ops-table">
                <thead>
                  <tr>
                    <th scope="col">{t("testPatients.field.label")}</th>
                    <th scope="col">{t("testPatients.field.tc")}</th>
                    <th scope="col">{t("testPatients.field.department_name")}</th>
                    <th scope="col">{t("testPatients.col.appointment")}</th>
                    <th scope="col">
                      <span className="ov-sr-only">{t("testPatients.remove")}</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((p) => (
                    <tr key={p.id}>
                      <td>{p.label}</td>
                      <td>{p.tc_masked}</td>
                      <td>{p.department_name}</td>
                      <td>
                        {p.appointment_id}
                        {p.appointment_time ? ` · ${p.appointment_time}` : ""}
                      </td>
                      <td>
                        <button
                          type="button"
                          className="ops-btn ops-btn--danger ops-btn--sm"
                          disabled={busy}
                          aria-label={t("testPatients.removeLabel", { label: p.label })}
                          onClick={() => void run(() => adminApi.testPatients.remove(p.id))}
                        >
                          {t("testPatients.remove")}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
        ) : null}
        <Card as="section" className="ops-card glass-thick" aria-labelledby={`${ids}-add`}>
          <h2 className="onp-group__title" id={`${ids}-add`}>
            {t("testPatients.add")}
          </h2>
          <form
            className="ops-form onp-tp"
            onSubmit={(e) => {
              e.preventDefault();
              void add();
            }}
          >
            {TEXT_FIELDS.map((k) => field(k))}
            {field("sex")}
            {field("age_years", "number")}
            {field("appointment_time", "time")}
            <div className="ops-actions onp-tp__actions">
              <Button type="submit" variant="primary" loading={busy}>
                {t("testPatients.save")}
              </Button>
            </div>
          </form>
        </Card>
      </div>
    </>
  );
}
