"use client";
import { Card, CardHeader, InlineError, Skeleton, SourceFooter, type SkeletonProps } from "@onvizit/ui";
import type { ReactNode } from "react";
import { SOURCE_LABEL } from "@/lib/labels";
import type { OpsState } from "@/lib/useOps";

type Props<T> = {
  id?: string;
  title: ReactNode;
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
export function DataCard<T>({ id, title, meta, action, state, skeleton = "chart", children, footer = true, source }: Props<T>) {
  const headingId = id ? `${id}-title` : undefined;
  return (
    <Card as="section" aria-labelledby={headingId} className="ops-card" id={id}>
      <CardHeader title={title} meta={meta} action={action} id={headingId} />
      {state.status === "loading" ? <Skeleton variant={skeleton} label="Veriler yükleniyor" /> : null}
      {state.status === "error" ? (
        <InlineError reason={state.error.message} onRetry={state.reload} title="Veri alınamadı" />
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
