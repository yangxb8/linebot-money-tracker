import { NextResponse } from "next/server";
import { setOwnUsageTier } from "@/lib/developer/server";

export async function PUT(request: Request) {
  try {
    const body = (await request.json()) as Record<string, unknown>;
    if ("isDeveloper" in body || "is_developer" in body) {
      return new NextResponse("invalid_body", { status: 400 });
    }
    const profile = await setOwnUsageTier(body.usageTier ?? body.usage_tier);
    return NextResponse.json({
      lineUserId: profile.lineUserId,
      usageTier: profile.usageTier,
    });
  } catch (error) {
    if (error instanceof Response) {
      return new NextResponse(await error.text(), { status: error.status });
    }
    console.error("developer_tier_failed", error);
    return new NextResponse("Internal Server Error", { status: 500 });
  }
}
