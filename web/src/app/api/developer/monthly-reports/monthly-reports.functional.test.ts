/**
 * web.api.developer_monthly_reports
 */
import { beforeEach, describe, expect, it, vi } from "vitest";

const listMonthlyReportsForTenant = vi.fn();
const deleteMonthlyReportForTenant = vi.fn();
const parseTenantParams = vi.fn((tenantType: string | null, tenantId: string | null) => {
  if (!tenantType || !tenantId) {
    throw new Response("tenant_type and tenant_id required", { status: 400 });
  }
  return { tenantType, tenantId };
});

vi.mock("@/lib/developer/server", () => ({
  listMonthlyReportsForTenant: (...args: unknown[]) => listMonthlyReportsForTenant(...args),
  deleteMonthlyReportForTenant: (...args: unknown[]) => deleteMonthlyReportForTenant(...args),
  parseTenantParams: (a: string | null, b: string | null) => parseTenantParams(a, b),
}));

import { DELETE, GET } from "@/app/api/developer/monthly-reports/route";

describe("developer monthly reports API", () => {
  beforeEach(() => {
    listMonthlyReportsForTenant.mockReset();
    deleteMonthlyReportForTenant.mockReset();
  });

  it("lists reports for accessible tenant", async () => {
    listMonthlyReportsForTenant.mockResolvedValue({
      tenantType: "user",
      tenantId: "U1",
      reports: [
        {
          periodStart: "2026-11-01",
          periodEnd: "2026-11-30",
          status: "ready",
          preparedAt: "2026-12-01T00:00:00.000Z",
        },
      ],
    });
    const res = await GET(
      new Request("http://localhost/api/developer/monthly-reports?tenantType=user&tenantId=U1"),
    );
    expect(res.status).toBe(200);
    const body = await res.json();
    expect(body.reports).toHaveLength(1);
  });

  it("deletes a report", async () => {
    deleteMonthlyReportForTenant.mockResolvedValue({
      deleted: true,
      tenantType: "group",
      tenantId: "C1",
      periodStart: "2026-11-01",
    });
    const res = await DELETE(
      new Request("http://localhost/api/developer/monthly-reports", {
        method: "DELETE",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          tenantType: "group",
          tenantId: "C1",
          periodStart: "2026-11-01",
        }),
      }),
    );
    expect(res.status).toBe(200);
    await expect(res.json()).resolves.toMatchObject({ deleted: true });
  });

  it("returns 404 when nothing to delete", async () => {
    deleteMonthlyReportForTenant.mockRejectedValue(new Response("not_found", { status: 404 }));
    const res = await DELETE(
      new Request("http://localhost/api/developer/monthly-reports", {
        method: "DELETE",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          tenantType: "user",
          tenantId: "U1",
          periodStart: "2026-01-01",
        }),
      }),
    );
    expect(res.status).toBe(404);
  });

  it("returns 403 for non-developer or inaccessible tenant", async () => {
    deleteMonthlyReportForTenant.mockRejectedValue(new Response("Forbidden", { status: 403 }));
    const res = await DELETE(
      new Request("http://localhost/api/developer/monthly-reports", {
        method: "DELETE",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          tenantType: "group",
          tenantId: "CX",
          periodStart: "2026-11-01",
        }),
      }),
    );
    expect(res.status).toBe(403);
  });
});
