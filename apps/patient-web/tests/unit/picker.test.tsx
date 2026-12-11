import { describe, expect, it, vi } from "vitest";
import { useState } from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { DepartmentPicker, matchDepartments, type PickerCopy } from "@/components/DepartmentPicker";
import { SessionRunner } from "@/booth/BoothApp";
import IdentityScreen from "@/screens/IdentityScreen";
import { tr } from "@/i18n/tr";
import { ar } from "@/i18n/ar";
import { en } from "@/i18n/en";
import { ru } from "@/i18n/ru";
import type { BoothContext, Department } from "@/lib/schemas";
import ctx from "../fixtures/context_session.json";
import staffCtx from "../fixtures/context_staff.json";
import startSession from "../fixtures/start_session.json";

const DEPTS: Department[] = [
  { code: "noroloji", name_tr: "Nöroloji", names: { en: "Neurology", ar: "طب الأعصاب", ru: "Неврология" } },
  { code: "kardiyoloji", name_tr: "Kardiyoloji", names: { en: "Cardiology", ar: "أمراض القلب", ru: "Кардиология" } },
  { code: "cocuk", name_tr: "Çocuk Sağlığı ve Hastalıkları", names: { en: "Paediatrics" } },
  { code: "goz", name_tr: "Göz Hastalıkları" },
  { code: "dahiliye", name_tr: "Dahiliye (İç Hastalıkları)" },
  { code: "kbb", name_tr: "Kulak Burun Boğaz" },
  { code: "uroloji", name_tr: "Üroloji" },
  { code: "genel_cerrahi", name_tr: "Genel Cerrahi" },
  { code: "ortopedi", name_tr: "Ortopedi ve Travmatoloji" },
  { code: "gogus", name_tr: "Göğüs Hastalıkları" },
];

const copy: PickerCopy = {
  list: tr.chat.deptList,
  search: tr.chat.deptSearch,
  none: tr.chat.deptNone,
  clear: tr.chat.deptClear,
  count: tr.chat.deptCount,
  suggested: tr.chat.deptBookedTag,
};

const names = (list: Department[]) => list.map((d) => d.code);

describe("matchDepartments: alphabetised, diacritics folded", () => {
  it("sorts by the Turkish alphabet (Ç after C, Ğ before Z, Ö after O, Ü after U)", () => {
    expect(names(matchDepartments(DEPTS, "", "tr"))).toEqual(["cocuk", "dahiliye", "genel_cerrahi", "gogus", "goz", "kardiyoloji", "kbb", "noroloji", "ortopedi", "uroloji"]);
  });

  it.each([
    ["noro", ["noroloji"]],
    ["NÖRO", ["noroloji"]],
    ["cocuk", ["cocuk"]],
    ["goz", ["goz"]],
    ["gogus", ["gogus"]],
    ["ic hastaliklari", ["dahiliye"]],
    ["İÇ", ["dahiliye"]],
    ["uro", ["uroloji"]],
    ["kulak bogaz", ["kbb"]],
    ["bogaz kulak", ["kbb"]],
    ["burun", ["kbb"]],
    ["   ", ["cocuk", "dahiliye", "genel_cerrahi", "gogus", "goz", "kardiyoloji", "kbb", "noroloji", "ortopedi", "uroloji"]],
  ])("%j finds %j", (q, expected) => {
    expect(names(matchDepartments(DEPTS, q, "tr"))).toEqual(expected);
  });

  it("matches the shown (localized) name and the Turkish one", () => {
    expect(names(matchDepartments(DEPTS, "cardio", "en"))).toEqual(["kardiyoloji"]);
    expect(names(matchDepartments(DEPTS, "kardiyo", "en"))).toEqual(["kardiyoloji"]);
    expect(names(matchDepartments(DEPTS, "القلب", "ar"))).toEqual(["kardiyoloji"]);
    expect(names(matchDepartments(DEPTS, "невро", "ru"))).toEqual(["noroloji"]);
  });
});

function Harness({ initial = null, onPick = () => undefined, lang = "tr" as const }: { initial?: string | null; onPick?: (d: Department) => void; lang?: "tr" | "ar" }) {
  const [value, setValue] = useState<string | null>(initial);
  return (
    <div dir={lang === "ar" ? "rtl" : "ltr"}>
      <DepartmentPicker
        departments={DEPTS}
        lang={lang}
        value={value}
        suggested="kardiyoloji"
        copy={copy}
        onPick={(d) => {
          setValue(d.code);
          onPick(d);
        }}
      />
    </div>
  );
}

describe("DepartmentPicker", () => {
  it("is a labelled search field and a listbox of large options, alphabetised, with the booked one tagged", () => {
    render(<Harness />);
    expect(screen.getByRole("searchbox", { name: tr.chat.deptSearch })).toBeInTheDocument();
    const list = screen.getByRole("listbox", { name: tr.chat.deptList });
    const opts = within(list).getAllByRole("option");
    expect(opts).toHaveLength(DEPTS.length);
    expect(opts[0]).toHaveTextContent("Çocuk Sağlığı ve Hastalıkları");
    expect(within(list).getByRole("option", { name: /Kardiyoloji/ })).toHaveTextContent(tr.chat.deptBookedTag);
    // One tab stop: only one option is in the tab order.
    expect(opts.filter((o) => o.tabIndex === 0)).toHaveLength(1);
  });

  it("search folds diacritics; no match says so, politely, with a way back", async () => {
    render(<Harness />);
    const box = screen.getByRole("searchbox", { name: tr.chat.deptSearch });
    await userEvent.type(box, "goz");
    expect(screen.getAllByRole("option").map((o) => o.textContent)).toEqual(["Göz Hastalıkları"]);
    expect(screen.getByRole("status")).toHaveTextContent(tr.chat.deptCount(1));
    await userEvent.clear(box);
    await userEvent.type(box, "xyz");
    expect(screen.queryAllByRole("option")).toHaveLength(0);
    expect(screen.getByText(tr.chat.deptNone)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: tr.chat.deptClear }));
    expect(screen.getAllByRole("option")).toHaveLength(DEPTS.length);
    expect(box).toHaveValue("");
  });

  it("a tap selects: aria-selected and a check", async () => {
    const onPick = vi.fn();
    render(<Harness onPick={onPick} />);
    await userEvent.click(screen.getByRole("option", { name: /Nöroloji/ }));
    expect(onPick).toHaveBeenCalledWith(expect.objectContaining({ code: "noroloji" }));
    expect(screen.getByRole("option", { selected: true })).toHaveTextContent("Nöroloji");
    expect(screen.getAllByRole("option", { selected: false })).toHaveLength(DEPTS.length - 1);
  });

  it("keyboard: ↓ from the search enters the list, arrows / Home / End move, Enter and Space choose", async () => {
    const onPick = vi.fn();
    render(<Harness onPick={onPick} />);
    const box = screen.getByRole("searchbox");
    box.focus();
    await userEvent.keyboard("{ArrowDown}");
    expect(document.activeElement).toHaveTextContent("Çocuk Sağlığı");
    await userEvent.keyboard("{ArrowDown}");
    expect(document.activeElement).toHaveTextContent("Dahiliye");
    await userEvent.keyboard("{ArrowRight}");
    expect(document.activeElement).toHaveTextContent("Genel Cerrahi");
    await userEvent.keyboard("{End}");
    expect(document.activeElement).toHaveTextContent("Üroloji");
    await userEvent.keyboard("{Home}");
    expect(document.activeElement).toHaveTextContent("Çocuk");
    await userEvent.keyboard("{ArrowUp}");
    expect(document.activeElement).toBe(box);
    await userEvent.keyboard("{ArrowDown}{ArrowDown}{Enter}");
    expect(onPick).toHaveBeenLastCalledWith(expect.objectContaining({ code: "dahiliye" }));
    await userEvent.keyboard("{ArrowDown} ");
    expect(onPick).toHaveBeenLastCalledWith(expect.objectContaining({ code: "genel_cerrahi" }));
  });

  it("Enter in the search picks the first match", async () => {
    const onPick = vi.fn();
    render(<Harness onPick={onPick} />);
    await userEvent.type(screen.getByRole("searchbox"), "kulak{Enter}");
    expect(onPick).toHaveBeenCalledWith(expect.objectContaining({ code: "kbb" }));
  });

  it("the selected option is the list's tab stop", () => {
    render(<Harness initial="ortopedi" />);
    const stop = screen.getAllByRole("option").filter((o) => o.tabIndex === 0);
    expect(stop).toHaveLength(1);
    expect(stop[0]).toHaveTextContent("Ortopedi");
    expect(stop[0]).toHaveAttribute("aria-selected", "true");
  });

  it("right-to-left: ← moves forward, → back (the visual order flips)", async () => {
    render(<Harness lang="ar" />);
    const first = screen.getAllByRole("option")[0]!;
    first.focus();
    await userEvent.keyboard("{ArrowLeft}");
    expect(document.activeElement).toBe(screen.getAllByRole("option")[1]);
    await userEvent.keyboard("{ArrowRight}");
    expect(document.activeElement).toBe(first);
  });
});

describe("picker copy is in every patient language", () => {
  it.each([
    ["tr", tr],
    ["en", en],
    ["ar", ar],
    ["ru", ru],
  ] as const)("%s", (_, d) => {
    for (const s of [d.chat.deptList, d.chat.deptSearch, d.chat.deptNone, d.chat.deptClear, d.chat.deptBookedTag, d.chat.deptCount(3)]) expect(s.trim()).not.toBe("");
  });
});

// --- In the booth -------------------------------------------------------------------------------

const booth = { ...(ctx as BoothContext), departments: DEPTS };
const sid = booth.session_id ?? "";

async function stateFixture(name: string) {
  return structuredClone((await import(`../fixtures/states/${name}.json`)).default) as Record<string, unknown>;
}

function mockApi(state: Record<string, unknown>, extra: Record<string, unknown> = {}) {
  const calls: { url: string; body: unknown }[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    calls.push({ url, body: init?.body && typeof init.body === "string" ? JSON.parse(init.body) : null });
    const key = Object.keys(extra).find((k) => url.endsWith(k));
    const body = key ? extra[key] : url.endsWith("/booth/phrases?lang=tr") ? { error: { code: "not_found" } } : state;
    const status = url.includes("/booth/phrases") ? 404 : url.endsWith("/booth/sessions") ? 201 : 200;
    return new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
  });
  return calls;
}
const posts = (calls: { url: string; body: unknown }[], path: string) => calls.filter((c) => c.url.endsWith(path)).map((c) => c.body);

describe("the patient picks a department in the chat", () => {
  it("“Başka bir bölüme geldim” opens the picker; a search and a tap choose it", async () => {
    const calls = mockApi(await stateFixture("department"), { "/department": await stateFixture("narrative") });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await userEvent.click(await screen.findByRole("button", { name: tr.chat.deptOther }));
    const list = await screen.findByRole("listbox", { name: tr.chat.deptList });
    expect(within(list).getAllByRole("option")).toHaveLength(DEPTS.length);
    // "Another department": nothing is pre-selected, the booked one only carries its tag.
    expect(within(list).queryByRole("option", { selected: true })).toBeNull();
    expect(within(list).getByRole("option", { name: /Kardiyoloji/ })).toHaveTextContent(tr.chat.deptBookedTag);
    // No old chip row of department names.
    expect(screen.queryByRole("button", { name: "Nöroloji" })).toBeNull();
    await userEvent.type(screen.getByRole("searchbox", { name: tr.chat.deptSearch }), "noro");
    await userEvent.click(within(list).getByRole("option", { name: /Nöroloji/ }));
    await waitFor(() => expect(posts(calls, "/department")).toEqual([{ code: "noroloji" }]));
  });

  it("with nothing booked the picker is shown straight away", async () => {
    const d = await stateFixture("department");
    d.booked_department = null;
    d.department = null;
    mockApi(d);
    render(<SessionRunner booth={booth} sessionId={sid} />);
    expect(await screen.findByRole("listbox", { name: tr.chat.deptList })).toBeInTheDocument();
  });

  it("Arabic: the picker is labelled in Arabic and shows the Arabic names", async () => {
    const d = await stateFixture("department");
    d.booked_department = null;
    d.department = null;
    d.language = "ar";
    mockApi(d);
    render(<SessionRunner booth={booth} sessionId={sid} />);
    const list = await screen.findByRole("listbox", { name: ar.chat.deptList });
    expect(within(list).getByRole("option", { name: /أمراض القلب/ })).toBeInTheDocument();
    expect(screen.getByRole("searchbox", { name: ar.chat.deptSearch })).toBeInTheDocument();
  });
});

describe("staff picks the booked department on P2", () => {
  const staff = { ...(staffCtx as BoothContext), departments: DEPTS };

  async function fill() {
    await userEvent.type(screen.getByLabelText("Ad"), "Deniz");
    await userEvent.type(screen.getByLabelText("Soyad"), "Kaya");
    await userEvent.type(screen.getByLabelText("Protokol numarası"), "123");
  }

  it("the same picker, in Turkish; the choice is sent as booked_department and can be cleared", async () => {
    const calls = mockApi({}, { "/booth/languages": [{ code: "tr", name: "Türkçe", dir: "ltr", reviewed: true }], "/booth/sessions": startSession });
    render(<IdentityScreen booth={staff} onStarted={() => undefined} />);
    const list = await screen.findByRole("listbox", { name: tr.identity.department });
    expect(screen.getByText(tr.identity.departmentHint)).toBeInTheDocument();
    await userEvent.type(screen.getByRole("searchbox", { name: tr.identity.departmentSearch }), "cocuk");
    await userEvent.click(within(list).getByRole("option", { name: /Çocuk/ }));
    expect(within(list).getByRole("option", { selected: true })).toHaveTextContent("Çocuk");
    await userEvent.click(screen.getByRole("button", { name: tr.identity.departmentUnset }));
    expect(within(list).queryByRole("option", { selected: true })).toBeNull();
    await userEvent.click(within(list).getByRole("option", { name: /Çocuk/ }));
    await fill();
    await userEvent.click(screen.getByRole("button", { name: tr.identity.start }));
    await waitFor(() => expect(posts(calls, "/booth/sessions")).toHaveLength(1));
    expect(posts(calls, "/booth/sessions")[0]).toMatchObject({ booked_department: "cocuk" });
  });

  it("left empty, booked_department is null (the patient chooses)", async () => {
    const calls = mockApi({}, { "/booth/languages": [{ code: "tr", name: "Türkçe", dir: "ltr", reviewed: true }], "/booth/sessions": startSession });
    render(<IdentityScreen booth={staff} onStarted={() => undefined} />);
    await screen.findByRole("listbox", { name: tr.identity.department });
    await fill();
    await userEvent.click(screen.getByRole("button", { name: tr.identity.start }));
    await waitFor(() => expect(posts(calls, "/booth/sessions")).toHaveLength(1));
    expect(posts(calls, "/booth/sessions")[0]).toMatchObject({ booked_department: null });
  });

  it("no department list (older api): no picker, booked_department null", async () => {
    const calls = mockApi({}, { "/booth/languages": [{ code: "tr", name: "Türkçe", dir: "ltr", reviewed: true }], "/booth/sessions": startSession });
    render(<IdentityScreen booth={{ ...staff, departments: [] }} onStarted={() => undefined} />);
    await screen.findByRole("heading", { name: tr.identity.title });
    expect(screen.queryByRole("listbox")).toBeNull();
    await fill();
    await userEvent.click(screen.getByRole("button", { name: tr.identity.start }));
    await waitFor(() => expect(posts(calls, "/booth/sessions")).toHaveLength(1));
    expect(posts(calls, "/booth/sessions")[0]).toMatchObject({ booked_department: null });
  });
});
