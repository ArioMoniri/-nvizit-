import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { Checkbox } from "../components/Checkbox";
import { TextField } from "../components/TextField";
import { NumberUnitField } from "../components/NumberUnitField";
import { fmtClinical } from "../format";

const meta: Meta = { title: "Components/Forms" };
export default meta;

export const CheckboxStory: StoryObj = {
  name: "Checkbox",
  render: function Render() {
    const [a, setA] = useState(true);
    return (
      <div style={{ display: "grid", gap: 4, maxWidth: 520 }}>
        <Checkbox label="Aydınlatma metnini okudum" description="KVKK kapsamında bilgilendirildim." checked={a} onChange={(e) => setA(e.target.checked)} />
        <Checkbox label="Yanıtlarımın doktoruma iletilmesini onaylıyorum" size="lg" />
        <Checkbox label="Devre dışı seçenek" disabled />
      </div>
    );
  },
};

export const TextFieldStory: StoryObj = {
  name: "TextField",
  render: () => (
    <div style={{ display: "grid", gap: 16, maxWidth: 420 }}>
      <TextField label="Telefon" hint="Başında 0 olmadan 10 hane" inputMode="tel" />
      <TextField label="Eklemek istediğiniz bir şey var mı?" multiline rows={3} />
      <TextField label="Doğum yılı" error="Lütfen 4 haneli bir yıl girin." defaultValue="19" />
    </div>
  ),
};

export const NumberUnitFieldStory: StoryObj = {
  name: "NumberUnitField",
  render: function Render() {
    const [t, setT] = useState<number | null>(37.5);
    const [w, setW] = useState<number | null>(1200);
    return (
      <div style={{ display: "grid", gap: 16, maxWidth: 360 }}>
        <NumberUnitField label="Ateş" unit="°C" value={t} onChange={setT} min={34} max={43} size="lg" />
        <NumberUnitField label="Günlük doz" unit="mg" value={w} onChange={setW} digits={0} hint="Gruplama yok: 1200 mg" />
        <p style={{ margin: 0 }}>Önizleme: {t !== null ? fmtClinical(t, "°C") : "—"}</p>
      </div>
    );
  },
};
