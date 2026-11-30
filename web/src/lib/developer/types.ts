export type UsageTier = "free" | "paid";

export type DeveloperProfile = {
  lineUserId: string;
  isDeveloper: boolean;
  usageTier: UsageTier;
};

export type MonthlyReportListItem = {
  periodStart: string;
  periodEnd: string;
  status: "preparing" | "ready" | "failed" | string;
  preparedAt: string | null;
};

export type MonthlyReportListResponse = {
  tenantType: string;
  tenantId: string;
  reports: MonthlyReportListItem[];
};
