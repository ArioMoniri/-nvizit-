import { notFound } from "next/navigation";
import { AvatarDemo } from "./AvatarDemo";

/**
 * 3D Viva demo page, for the owner's review and its CI checks only: built only when
 * `NEXT_PUBLIC_ONVIZIT_AVATAR3D_DEMO=1` (the demo workflow sets it), a 404 in every other build. Linked from nowhere.
 */
export default function Page() {
  if (process.env.NEXT_PUBLIC_ONVIZIT_AVATAR3D_DEMO !== "1") notFound();
  return <AvatarDemo />;
}
