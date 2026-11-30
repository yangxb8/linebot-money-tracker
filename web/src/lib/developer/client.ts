import type {
  DeveloperProfile,
  MonthlyReportListResponse,
  UsageTier,
} from "@/lib/developer/types";

export async function fetchDeveloperMe(): Promise<DeveloperProfile> {
  const res = await fetch("/api/developer/me", { cache: "no-store" });
  if (!res.ok) {
    throw new Error(`developer_me_${res.status}`);
  }
  return (await res.json()) as DeveloperProfile;
}

export async function setDeveloperTier(usageTier: UsageTier): Promise<DeveloperProfile> {
  const res = await fetch("/api/developer/tier", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ usageTier }),
  });
  if (!res.ok) {
    throw new Error(`developer_tier_${res.status}`);
  }
  return (await res.json()) as DeveloperProfile;
}

export async function fetchDeveloperMonthlyReports(
  tenantType: string,
  tenantId: string,
): Promise<MonthlyReportListResponse> {
  const qs = new URLSearchParams({ tenantType, tenantId });
  const res = await fetch(`/api/developer/monthly-reports?${qs.toString()}`, {
    cache: "no-store",
  });
  if (!res.ok) {
    throw new Error(`developer_reports_${res.status}`);
  }
  return (await res.json()) as MonthlyReportListResponse;
}

export async function deleteDeveloperMonthlyReport(input: {
  tenantType: string;
  tenantId: string;
  periodStart: string;
}): Promise<void> {
  const res = await fetch("/api/developer/monthly-reports", {
    method: "DELETE",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
  if (!res.ok) {
    throw new Error(`developer_delete_report_${res.status}`);
  }
}

/** Pure gate helper for Settings menu / tests. */
export function showDeveloperSettings(isDeveloper: boolean): boolean {
  return Boolean(isDeveloper);
}
