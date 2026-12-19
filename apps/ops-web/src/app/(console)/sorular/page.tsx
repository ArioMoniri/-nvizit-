import { Suspense } from "react";
import { QuestionsScreen } from "@/screens/Questions";

export default function Page() {
  return (
    <Suspense>
      <QuestionsScreen />
    </Suspense>
  );
}
