"use client";
import { useMemo, useState } from "react";
import type { LocaliseRegion, SpotPoint } from "@/lib/schemas";
import { BodyMap, focusView, type Spot } from "./BodyMap";
import { Key } from "./Dock";
import { MapOffer } from "./bodymap/offer";
import { siteRollup } from "./bodymap/sites";

/**
 * The spot step (owner decision 2026-12-26, with C-MED's conditions; design: c-icons-region-to-point-design).
 *
 * After the body-place cards («Devam»), the map opens on each picked card's region in turn, zoomed and lit: the patient
 * taps the exact place (a ring; a re-tap moves it) or says «Bilmiyorum / Atla». The card's `code` stays the only answer
 * that red flags, routing and the summary read; the point only draws the clinician's dot. A tap on another part asks
 * whether they want to change their choice («Evet»: back to the cards, the card still picked); the map never changes
 * the region. Every word is the server's signed overlay (`q.spot_step.ui`); without it there is no step.
 */

/** One point, as it goes with the answer (absent for a card skipped with «Bilmiyorum / Atla»). */
export type SpotRecord = SpotPoint;

/** Cards the step never opens for (C-MED): no single place, or not on the map in v1.0.1 («Göğüs», «Boğaz»). */
// The genital area: no point asked (owner decision 2026-12-26, privacy), the card only.
const SKIP = new Set(["tum_vucut", "ameliyat_yeri", "diger", "bogaz", "agiz_bogaz", "gogus", "cinsel_bolge", "genital", "genital_bolge"]);
const SPREAD = /(^|_)(yaygin|her_yer)(_|$)/;

/** The words the step needs before it can show (all signed); the counter is optional. */
export const SPOT_WORDS = ["heading", "skip", "outside", "outside_yes", "outside_no"] as const;

export const spotWordsReady = (ui: Readonly<Record<string, string>> | null | undefined): ui is Readonly<Record<string, string>> => !!ui && SPOT_WORDS.every((k) => !!ui[k]?.trim());

export function spotOffer(item: string, regions: readonly LocaliseRegion[], child: boolean): MapOffer {
  return new MapOffer(regions, [], child, siteRollup(item));
}

/** The picked cards the step opens, in the order they were picked. */
export function spotCodes(item: string, picked: readonly string[], offer: MapOffer): string[] {
  return picked.filter((c) => !SKIP.has(c) && !SPREAD.test(c) && !!siteRollup(item) && focusView(offer, c) !== null);
}

export interface SpotRun {
  item: string;
  codes: string[];
  i: number;
  spots: (Spot | null)[];
}

/** The step's one heading (the stage's headline while the step is on): the card's name in the signed line. */
export const spotHeading = (ui: Readonly<Record<string, string>>, label: string) => ui.heading!.replace("{region}", label);

export function SpotStep({
  run,
  regions,
  ui,
  next,
  child,
  proxy,
  bodyUi,
  onSpot,
  onSkip,
  onNext,
  onChange,
}: {
  run: SpotRun;
  regions: readonly LocaliseRegion[];
  /** The step's signed words. */
  ui: Readonly<Record<string, string>>;
  /** «Devam» (the stage's signed word). */
  next: string;
  child: boolean;
  proxy: boolean;
  /** The map's own signed words (side words), when the server sends them. */
  bodyUi: Readonly<Record<string, string>>;
  onSpot: (s: Spot) => void;
  onSkip: () => void;
  onNext: () => void;
  /** «Evet» to the outside tap's question: back to the cards. */
  onChange: () => void;
}) {
  const code = run.codes[run.i]!;
  const spot = run.spots[run.i] ?? null;
  const [asking, setAsking] = useState(false);
  const item = run.item;
  const mapRegions = useMemo(() => regions.map((r) => ({ ...r })), [regions]);
  const n = run.codes.length;
  const counter = n > 1 && ui.counter ? ui.counter.replace("{i}", String(run.i + 1)).replace("{n}", String(n)) : null;
  return (
    <div className="sg-spot" data-code={code}>
      {counter ? (
        <p className="sg-spot-n" aria-live="polite">
          {counter}
        </p>
      ) : null}
      <div className="sg-spot-map">
        <BodyMap
          key={`${item}:${code}`}
          regions={mapRegions}
          view="front"
          picked={[]}
          ui={bodyUi}
          item={item}
          child={child}
          proxy={proxy}
          onSet={() => undefined}
          focus={code}
          spot={spot}
          onSpot={(s) => {
            setAsking(false);
            onSpot(s);
          }}
          onOutside={() => setAsking(true)}
        />
        {asking ? (
          <div className="sg-spot-ask bm-glass" role="alertdialog" aria-label={ui.outside}>
            <p dir="auto">{ui.outside}</p>
            <div className="sg-row">
              <Key kind="quiet" grow n={0} onClick={() => setAsking(false)}>
                {ui.outside_no}
              </Key>
              <Key kind="quiet" grow n={1} onClick={onChange}>
                {ui.outside_yes}
              </Key>
            </div>
          </div>
        ) : null}
      </div>
      <div className="sg-row">
        <Key kind="quiet" grow n={0} wrap onClick={onSkip}>
          {ui.skip}
        </Key>
      </div>
      <Key kind="pri" grow n={1} disabled={!spot} onClick={onNext}>
        {next}
      </Key>
    </div>
  );
}
