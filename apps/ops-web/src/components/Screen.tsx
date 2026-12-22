"use client";
import { FocalCard, PageHeader, SegmentedControl, Skeleton, SourceFooter, type FocalKpi } from "@onvizit/ui";
import { Button } from "@/components/ui";
import { fmtTime } from "@onvizit/ui/format";
import { useContext, type ReactNode } from "react";
import { SOURCE_LABEL } from "@/lib/labels";
import { RANGE_OPTIONS } from "@/lib/range";
import type { Sentence } from "@/lib/sentence";
import type { Envelope, RangeName } from "@/lib/types";
import { RefreshContext } from "@/lib/useOps";
import { OpsEventFeed } from "./OpsEventFeed";
import { SentenceText } from "./Sentence";

export type FocalSpec = {
  state: "loading" | "error" | "ready";
  /** Small coloured card label (icon + words), as in the ops reference anatomy. */
  label?: string;
  icon?: "check" | "clock" | "alert" | "info" | "archive" | "platform" | "bell" | "mic" | "spark" | "hospital";
  tone?: "accent" | "green" | "orange" | "red" | "neutral";
  sentence?: Sentence;
  kpis?: FocalKpi[];
  chart?: ReactNode;
  error?: ReactNode;
};

type Props = {
  title: string;
  meta: string;
  range?: { value: RangeName; onChange: (r: RangeName) => void };
  /** The page's single dark primary action. Defaults to reloading every dataset. */
  primary?: ReactNode;
  focal: FocalSpec;
  side?: ReactNode;
  /** KPI tiles shown as a uniform strip under the page header (Cloudflare-style metrics row). */
  kpis?: ReactNode;
  feedTopic?: string;
  source?: Envelope<unknown> | null;
  children?: ReactNode;
};

/** Page anatomy shared by A1–A9: meta, title, range + primary, focal card, side KPIs, feed, sections, source. */
export function Screen({ title, meta, range, primary, focal, side, kpis, feedTopic, source, children }: Props) {
  const { bump } = useContext(RefreshContext);
  return (
    <>
      <PageHeader
        className="ops-header"
        module="ops"
        meta={meta}
        title={title}
        range={
          range ? (
            <div className="ops-range glass-pill">
              <SegmentedControl<RangeName> label="Zaman aralığı" options={RANGE_OPTIONS} value={range.value} onChange={range.onChange} />
            </div>
          ) : undefined
        }
        primaryAction={
          primary ?? (
            <Button variant="secondary" onClick={bump}>
              Yenile
            </Button>
          )
        }
      />
      {kpis ? (
        <section className="ops-kpis" aria-label="Temel göstergeler">
          {kpis}
        </section>
      ) : null}
      <div className="ops-grid">
        <div className="ops-grid__main">
          <section aria-label="Özet" className="ops-focal" aria-busy={focal.state === "loading"}>
            {focal.state === "ready" && focal.sentence ? (
              <FocalCard
                label={focal.label}
                icon={focal.icon}
                tone={focal.tone ?? "accent"}
                className="glass-thick"
                meta={source ? fmtTime(source.updated_at) : undefined}
                headline={<SentenceText sentence={focal.sentence} />}
                kpis={focal.kpis}
                chart={focal.chart}
              />
            ) : focal.state === "error" ? (
              focal.error
            ) : (
              <Skeleton variant="card" label="Özet yükleniyor" />
            )}
          </section>
          {children}
        </div>
        <aside className="ops-grid__side" aria-label="Göstergeler ve olay akışı">
          {side}
          <OpsEventFeed topic={feedTopic} />
        </aside>
      </div>
      {source ? (
        <footer className="ops-page-footer">
          <SourceFooter source={SOURCE_LABEL[source.source] ?? source.source} updatedAt={source.updated_at} />
        </footer>
      ) : null}
    </>
  );
}
