"use client";
import { Card, CardHeader, InlineError, Skeleton, SourceFooter, type SkeletonProps } from "@onvizit/ui";
import { useId, type ReactNode } from "react";
import { reasonLabel, sourceLabel } from "@/lib/health";
import { SOURCE_LABEL } from "@/lib/labels";
import type { OpsError, OpsState } from "@/lib/useOps";

type Props<T> = {
  id?: string;
  title: ReactNode;
  icon?: "check" | "clock" | "alert" | "info" | "archive" | "platform" | "bell" | "mic" | "spark" | "hospital" | "inbox" | "retry";
  tone?: "accent" | "green" | "orange" | "red" | "neutral";
  /** Optional sentence under the label. */
  headline?: ReactNode;
  meta?: ReactNode;
  action?: ReactNode;
  state: OpsState<T> & { reload: () => void };
  skeleton?: SkeletonProps["variant"];
  children: (data: T) => ReactNode;
  footer?: boolean;
  /** Overrides the envelope source when a card shows one upstream of a composite response (e.g. Tempo traces). */
  source?: string;
};

/** A card that owns its loading (skeleton), error (reason + retry) and age (source footer) states. */
export function DataCard<T>({ id, title, icon, tone = "accent", headline, meta, action, state, skeleton = "chart", children, footer = true, source }: Props<T>) {
  const autoId = useId();
  const headingId = id ? `${id}-title` : autoId;
  return (
    <Card as="section" aria-labelledby={headingId} className="ops-card glass-thick" id={id}>
      <CardHeader
        label={
          <span role="heading" aria-level={3} id={headingId}>
            {title}
          </span>
        }
        icon={icon}
        tone={tone}
        title={headline}
        meta={meta}
        action={action}
      />
      {state.status === "loading" ? <Skeleton variant={skeleton} label="Veriler yükleniyor" /> : null}
      {state.status === "error" ? (
        <OpsErrorBox error={state.error} onRetry={state.reload} title="Veri alınamadı" />
      ) : null}
      {state.status === "ready" ? (
        <>
          {children(state.data.data)}
          {footer ? (
            <SourceFooter source={SOURCE_LABEL[source ?? state.data.source] ?? source ?? state.data.source} updatedAt={state.data.updated_at} />
          ) : null}
        </>
      ) : null}
    </Card>
  );
}

/** "Veri alınamadı" with the message, which source failed, why (plain Turkish) and the API's error code. */
export function OpsErrorBox({ error, onRetry, title }: { error: OpsError; onRetry?: () => void; title?: string }) {
  const detail = [
    error.source ? `Kaynak: ${sourceLabel(error.source)}` : null,
    error.reason ? `Neden: ${reasonLabel(error.reason)}` : null,
    `Kod: ${error.code}`,
  ]
    .filter(Boolean)
    .join(" · ");
  return (
    <InlineError
      title={title}
      onRetry={onRetry}
      reason={
        <>
          <span>{error.message}</span>
          <span className="ops-errdetail">{detail}</span>
        </>
      }
    />
  );
}
