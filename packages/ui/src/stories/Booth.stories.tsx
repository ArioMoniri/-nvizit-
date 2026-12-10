import type { Meta, StoryObj } from "@storybook/react-vite";
import { useEffect, useState } from "react";
import { VoiceOrb, type VoiceOrbState } from "../components/VoiceOrb";
import { Typewriter } from "../components/Typewriter";
import { ChatBubble } from "../components/ChatBubble";
import { AnswerButton } from "../components/AnswerButton";
import { ProgressHonest } from "../components/ProgressHonest";
import { QuestionStage } from "../components/QuestionStage";
import { ModeSwitch, type InputMode } from "../components/ModeSwitch";
import { SignaturePad } from "../components/SignaturePad";
import { SuccessMark } from "../components/SuccessMark";
import { AlarmTakeover } from "../components/AlarmTakeover";
import { Card } from "../components/Card";
import { Button } from "../components/Button";
import { NOW } from "../../tests/fixtures/data";

const meta: Meta = { title: "Booth", parameters: { layout: "padded" } };
export default meta;

export const VoiceOrbStates: StoryObj = {
  name: "VoiceOrb",
  render: () => (
    <div style={{ display: "flex", flexWrap: "wrap", gap: 32 }}>
      {(["idle", "listening", "thinking", "speaking"] as VoiceOrbState[]).map((s) => (
        <VoiceOrb key={s} state={s} level={s === "listening" ? 0.55 : s === "speaking" ? 0.35 : 0} size={140} />
      ))}
    </div>
  ),
};

export const VoiceOrbLive: StoryObj = {
  name: "VoiceOrb (canlı seviye)",
  tags: ["no-visual"],
  render: function Render() {
    const [level, setLevel] = useState(0);
    const [state, setState] = useState<VoiceOrbState>("listening");
    useEffect(() => {
      let raf = 0;
      const t0 = performance.now();
      const loop = (t: number) => {
        const s = (t - t0) / 1000;
        setLevel(Math.max(0, Math.sin(s * 5) * 0.4 + Math.sin(s * 13) * 0.25 + 0.35));
        raf = requestAnimationFrame(loop);
      };
      raf = requestAnimationFrame(loop);
      return () => cancelAnimationFrame(raf);
    }, []);
    return (
      <div style={{ display: "grid", justifyItems: "center", gap: 16 }}>
        <VoiceOrb state={state} level={level} size={200} />
        <div style={{ display: "flex", gap: 8 }}>
          {(["idle", "listening", "thinking", "speaking"] as VoiceOrbState[]).map((s) => (
            <Button key={s} variant={s === state ? "primary" : "secondary"} onClick={() => setState(s)}>
              {s}
            </Button>
          ))}
        </div>
      </div>
    );
  },
};

const sentence = "Merhaba, ben Önvizit. Doktorunuzla görüşmeden önce size birkaç kısa soru soracağım. Hazır olduğunuzda başlayalım.";

export const TypewriterStory: StoryObj = {
  name: "Typewriter",
  render: () => (
    <Card padding="lg" style={{ maxWidth: 720 }}>
      <Typewriter text={sentence} spokenIndex={6} />
    </Card>
  ),
};

export const TypewriterStreaming: StoryObj = {
  name: "Typewriter (akış)",
  tags: ["no-visual"],
  render: function Render() {
    const words = sentence.split(" ");
    const [n, setN] = useState(0);
    useEffect(() => {
      if (n >= words.length) return;
      const t = setTimeout(() => setN((x) => x + 1 + Math.floor(Math.random() * 3)), 260);
      return () => clearTimeout(t);
    }, [n, words.length]);
    return (
      <Card padding="lg" style={{ maxWidth: 720 }}>
        <Typewriter text={words.slice(0, n).join(" ")} streaming={n < words.length} />
        <div style={{ marginTop: 16 }}>
          <Button variant="secondary" onClick={() => setN(0)}>Baştan</Button>
        </div>
      </Card>
    );
  },
};

export const ChatBubbleStory: StoryObj = {
  name: "ChatBubble",
  render: () => (
    <div style={{ display: "flex", flexDirection: "column", gap: 12, maxWidth: 640 }}>
      <ChatBubble role="assistant" at={NOW}>Ağrınız ne zaman başladı?</ChatBubble>
      <ChatBubble role="patient" at={NOW}>Dün akşam, yemekten sonra.</ChatBubble>
      <ChatBubble role="assistant" pending />
    </div>
  ),
};

export const ProgressHonestStory: StoryObj = {
  name: "ProgressHonest",
  render: () => (
    <div style={{ display: "flex", flexWrap: "wrap", gap: 32, alignItems: "center" }}>
      <ProgressHonest value={0.35} label="Ön görüşme" />
      <ProgressHonest value={0.72} label="Ön görüşme" size={96} caption="Yaklaşık 2 dakika kaldı" />
      <ProgressHonest value={1} label="Ön görüşme" size={96} caption="Tamamlandı" />
      <div style={{ width: 320 }}>
        <ProgressHonest variant="bar" value={5} max={9} label="Sorular" valueText="5 / 9" caption="Yeni sorular eklenirse çubuk geri gitmez." />
      </div>
    </div>
  ),
};

const questions = [
  { id: "q1", text: "Şikâyetiniz ne zaman başladı?", answers: ["Bugün", "Bu hafta", "Daha önce"] },
  { id: "q2", text: "Ağrınız var mı?", answers: ["Evet", "Hayır"] },
  { id: "q3", text: "Düzenli kullandığınız bir ilaç var mı?", answers: ["Evet", "Hayır", "Emin değilim"] },
];

export const AnswerButtonStory: StoryObj = {
  name: "AnswerButton",
  render: () => (
    <div style={{ display: "grid", gap: 12, maxWidth: 560 }}>
      <AnswerButton leading="1" selected>Evet</AnswerButton>
      <AnswerButton leading="2" description="Son bir hafta içinde">Hayır</AnswerButton>
      <AnswerButton leading="3">Emin değilim</AnswerButton>
    </div>
  ),
};

export const QuestionFlow: StoryObj = {
  name: "QuestionStage (soru akışı)",
  render: function Render() {
    const [i, setI] = useState(0);
    const [dir, setDir] = useState<1 | -1>(1);
    const [picked, setPicked] = useState<string | null>(null);
    const [mode, setMode] = useState<InputMode>("text");
    const q = questions[i % questions.length]!;
    const choose = (a: string) => {
      setPicked(a);
      setTimeout(() => {
        setDir(1);
        setI((x) => x + 1);
        setPicked(null);
      }, 420);
    };
    return (
      <div style={{ maxWidth: 640, display: "grid", gap: 20 }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
          <ProgressHonest value={Math.min(i, questions.length)} max={questions.length} label="Ön görüşme" size={52} showValue={false} />
          <ModeSwitch value={mode} onChange={setMode} />
        </div>
        <Card padding="lg">
          <QuestionStage stepKey={q.id + i} direction={dir}>
            <h2 style={{ font: "800 30px/1.2 var(--font-sans)", letterSpacing: "-0.02em", margin: "0 0 20px" }}>{q.text}</h2>
            <div style={{ display: "grid", gap: 12 }}>
              {q.answers.map((a, k) => (
                <AnswerButton key={a} leading={String(k + 1)} selected={picked === a} onClick={() => choose(a)}>
                  {a}
                </AnswerButton>
              ))}
            </div>
          </QuestionStage>
        </Card>
        <div>
          <Button variant="ghost" disabled={i === 0} onClick={() => { setDir(-1); setI((x) => Math.max(0, x - 1)); }}>
            Önceki soru
          </Button>
        </div>
      </div>
    );
  },
};

export const ModeSwitchStory: StoryObj = {
  name: "ModeSwitch",
  render: function Render() {
    const [m, setM] = useState<InputMode>("voice");
    return <ModeSwitch value={m} onChange={setM} />;
  },
};

export const SignaturePadStory: StoryObj = {
  name: "SignaturePad",
  render: function Render() {
    const [done, setDone] = useState(false);
    const [has, setHas] = useState(false);
    return (
      <div style={{ maxWidth: 640, display: "grid", gap: 12 }}>
        <SignaturePad label="İmzanız" onChange={(v) => setHas(v !== null)} complete={done} />
        <Button disabled={!has || done} onClick={() => setDone(true)}>İmzayı onayla</Button>
      </div>
    );
  },
};

export const SignatureComplete: StoryObj = {
  name: "SignaturePad (tamamlandı)",
  render: () => (
    <div style={{ maxWidth: 640 }}>
      <SignaturePad label="İmzanız" onChange={() => undefined} complete />
    </div>
  ),
};

export const SuccessMarkStory: StoryObj = {
  name: "SuccessMark",
  render: () => <SuccessMark label="Özetiniz doktorunuza iletildi" />,
};

export const AlarmTakeoverStory: StoryObj = {
  name: "AlarmTakeover (RED)",
  parameters: { layout: "fullscreen" },
  render: () => (
    <div style={{ minHeight: 560 }}>
      <AlarmTakeover
        title="Lütfen yerinizde bekleyin"
        message="Verdiğiniz yanıtlar hemen bir sağlık çalışanı tarafından görülmeli. Bir görevli şu anda yanınıza geliyor."
        actions={<Button size="booth" variant="danger">Görevliyi şimdi çağır</Button>}
      />
    </div>
  ),
};
