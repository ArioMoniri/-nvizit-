import { forward } from "@/server/bff";

export const dynamic = "force-dynamic";

type Ctx = { params: Promise<{ path: string[] }> };

export async function GET(request: Request, { params }: Ctx) {
  return forward(request, (await params).path);
}

export async function POST(request: Request, { params }: Ctx) {
  return forward(request, (await params).path);
}

export async function PUT(request: Request, { params }: Ctx) {
  return forward(request, (await params).path);
}
