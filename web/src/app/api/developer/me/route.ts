import { NextResponse } from "next/server";
import { getDeveloperMe } from "@/lib/developer/server";

export async function GET() {
  try {
    const profile = await getDeveloperMe();
    return NextResponse.json(profile);
  } catch (error) {
    if (error instanceof Response) {
      return new NextResponse(await error.text(), { status: error.status });
    }
    console.error("developer_me_failed", error);
    return new NextResponse("Internal Server Error", { status: 500 });
  }
}
