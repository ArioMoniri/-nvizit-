import { forward } from "@/server/bff";
import { bffRoute, measured } from "@/server/metrics";

export const dynamic = "force-dynamic";

type Ctx = { params: Promise<{ path: string[] }> };

async function handle(request: Request, { params }: Ctx) {
  const path = (await params).path;
  return measured(bffRoute(path), request.method, () => forward(request, path));
}

export const GET = handle;
export const POST = handle;
export const PUT = handle;
