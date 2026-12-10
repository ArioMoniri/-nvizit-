"use client";
import { useState } from "react";
import { Button } from "@onvizit/ui";
import { tr } from "@/i18n/tr";
import { ScreenHead } from "@/components/Shell";
import { AnswerButton } from "@/components/AnswerButton";
import type { ScreenProps } from "@/booth/types";

/** P3 Bölüm — confirm the booked department or pick another. */
export default function DepartmentScreen({ sessionId, state, booth, act, busy }: ScreenProps) {
  const booked = state.booked_department ?? state.department;
  const [changing, setChanging] = useState(!booked);
  const choose = (code: string) => void act((api) => api.department(sessionId, code));
  const others = booth.departments.filter((d) => d.code !== booked?.code);

  return (
    <section className="pw-panel" aria-labelledby="dept-title">
      <ScreenHead meta={tr.department.meta} title={tr.department.title} id="dept-title" />
      {booked && !changing ? (
        <>
          <div className="pw-focal">
            <p className="pw-lead">{tr.department.booked}</p>
            <p className="pw-focal__value">{booked.name_tr}</p>
          </div>
          <div className="pw-answers pw-answers--2">
            <AnswerButton disabled={busy} onClick={() => choose(booked.code)}>
              {tr.department.confirm}
            </AnswerButton>
            <AnswerButton tone="quiet" disabled={busy || others.length === 0} onClick={() => setChanging(true)}>
              {tr.department.change}
            </AnswerButton>
          </div>
        </>
      ) : (
        <>
          {!booked ? <p className="pw-lead">{tr.department.noneBooked}</p> : null}
          {others.length === 0 && !booked ? (
            <p className="pw-notice" role="status">
              {tr.department.noList}
            </p>
          ) : (
            <fieldset className="pw-fieldset">
              <legend className="pw-card-title">{tr.department.choose}</legend>
              <div className="pw-answers pw-answers--2">
                {(booked ? [booked, ...others] : others).map((d) => (
                  <AnswerButton key={d.code} disabled={busy} onClick={() => choose(d.code)}>
                    {d.name_tr}
                  </AnswerButton>
                ))}
              </div>
            </fieldset>
          )}
          {booked ? (
            <div className="pw-actions">
              <Button variant="ghost" size="lg" onClick={() => setChanging(false)}>
                {tr.common.back}
              </Button>
            </div>
          ) : null}
        </>
      )}
    </section>
  );
}
