import { Suspense } from "react";
import { QuestionAdminScreen } from "@/screens/questionAdmin/QuestionAdmin";

export default function Page() {
  return (
    <Suspense>
      <QuestionAdminScreen />
    </Suspense>
  );
}
