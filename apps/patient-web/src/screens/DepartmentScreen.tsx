"use client";
import { useState } from "react";
import { AnswerButton, Button } from "@onvizit/ui";
import { useI18n } from "@/i18n/context";
import { ScreenHead } from "@/components/Shell";
import { departmentName } from "@/lib/localize";
import type { ScreenProps } from "@/booth/types";

/** P3 Bölüm — confirm the booked department or pick another. */
export default function DepartmentScreen({ sessionId, state, booth, act, busy }: ScreenProps) {
  const { t, lang } = useI18n();
  const booked = state.booked_department ?? state.department;
  const [changing, setChanging] = useState(!booked);
  const choose = (code: string) => void act((api) => api.department(sessionId, code));
  const others = booth.departments.filter((d) => d.code !== booked?.code);

  return (
    <section className="pw-panel" aria-labelledby="dept-title">
      <ScreenHead meta={t.department.meta} title={t.department.title} id="dept-title" />
      {booked && !changing ? (
        <>
          <div className="pw-focal glass-thick">
            <p className="pw-lead">{t.department.booked}</p>
            <p className="pw-focal__value">{departmentName(booked, lang)}</p>
          </div>
          <div className="pw-answers pw-answers--2">
            <AnswerButton disabled={busy} onClick={() => choose(booked.code)}>
              {t.department.confirm}
            </AnswerButton>
            <AnswerButton className="pw-answer--quiet" disabled={busy || others.length === 0} onClick={() => setChanging(true)}>
              {t.department.change}
            </AnswerButton>
          </div>
        </>
      ) : (
        <>
          {!booked ? <p className="pw-lead">{t.department.noneBooked}</p> : null}
          {others.length === 0 && !booked ? (
            <p className="pw-notice" role="status">
              {t.department.noList}
            </p>
          ) : (
            <fieldset className="pw-fieldset">
              <legend className="pw-card-title">{t.department.choose}</legend>
              <div className="pw-answers pw-answers--2">
                {(booked ? [booked, ...others] : others).map((d) => (
                  <AnswerButton key={d.code} disabled={busy} onClick={() => choose(d.code)}>
                    {departmentName(d, lang)}
                  </AnswerButton>
                ))}
              </div>
            </fieldset>
          )}
          {booked ? (
            <div className="pw-actions">
              <Button variant="ghost" size="lg" onClick={() => setChanging(false)}>
                {t.common.back}
              </Button>
            </div>
          ) : null}
        </>
      )}
    </section>
  );
}
