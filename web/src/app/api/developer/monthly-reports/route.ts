import { NextResponse } from "next/server";
import {
  deleteMonthlyReportForTenant,
  listMonthlyReportsForTenant,
  parseTenantParams,
} from "@/lib/developer/server";

export async function GET(request: Request) {
  try {
    const url = new URL(request.url);
    const { tenantType, tenantId } = parseTenantParams(
      url.searchParams.get("tenantType") ?? url.searchParams.get("tenant_type"),
      url.searchParams.get("tenantId") ?? url.searchParams.get("tenant_id"),
    );
    const payload = await listMonthlyReportsForTenant(tenantType, tenantId);
    return NextResponse.json(payload);
  } catch (error) {
    if (error instanceof Response) {
      return new NextResponse(await error.text(), { status: error.status });
    }
    console.error("developer_list_reports_failed", error);
    return new NextResponse("Internal Server Error", { status: 500 });
  }
}

export async function DELETE(request: Request) {
  try {
    const body = (await request.json()) as Record<string, unknown>;
    const { tenantType, tenantId } = parseTenantParams(
      (body.tenantType as string | null) ?? (body.tenant_type as string | null),
      (body.tenantId as string | null) ?? (body.tenant_id as string | null),
    );
    const periodStart = String(
      body.periodStart ?? body.period_start ?? "",
    ).trim();
    const result = await deleteMonthlyReportForTenant({
      tenantType,
      tenantId,
      periodStart,
    });
    return NextResponse.json(result);
  } catch (error) {
    if (error instanceof Response) {
      return new NextResponse(await error.text(), { status: error.status });
    }
    console.error("developer_delete_report_failed", error);
    return new NextResponse("Internal Server Error", { status: 500 });
  }
}
