import { createAdminClient } from "@/lib/supabase/admin";
import { createClient } from "@/lib/supabase/server";
import {
  assertTenantAccess,
  parseTenantParams,
} from "@/lib/periodic/tenant-access";
import type {
  DeveloperProfile,
  MonthlyReportListItem,
  UsageTier,
} from "@/lib/developer/types";

export { parseTenantParams };

const VALID_TIERS = new Set<UsageTier>(["free", "paid"]);

function normalizeTier(value: unknown): UsageTier {
  const tier = String(value ?? "free").trim().toLowerCase();
  return tier === "paid" ? "paid" : "free";
}

async function requireAuthUser() {
  const supabase = await createClient();
  const {
    data: { user },
  } = await supabase.auth.getUser();
  if (!user) {
    throw new Response("Unauthorized", { status: 401 });
  }
  return supabase;
}

export async function resolveSessionLineUserId(): Promise<{
  supabase: Awaited<ReturnType<typeof createClient>>;
  lineUserId: string;
}> {
  const supabase = await requireAuthUser();
  const { data: lineUserId, error } = await supabase.rpc("current_line_user_id");
  if (error || !lineUserId) {
    throw new Response("Unauthorized", { status: 401 });
  }
  return { supabase, lineUserId: String(lineUserId) };
}

async function loadProfileRow(lineUserId: string): Promise<{
  is_developer: boolean;
  usage_tier: string;
} | null> {
  const admin = createAdminClient();
  const { data, error } = await admin
    .from("line_user_profiles")
    .select("is_developer,usage_tier")
    .eq("line_user_id", lineUserId)
    .maybeSingle();
  if (error) {
    throw new Response(error.message, { status: 400 });
  }
  return data;
}

export async function getDeveloperMe(): Promise<DeveloperProfile> {
  const { lineUserId } = await resolveSessionLineUserId();
  const row = await loadProfileRow(lineUserId);
  return {
    lineUserId,
    isDeveloper: Boolean(row?.is_developer),
    usageTier: normalizeTier(row?.usage_tier),
  };
}

export async function requireDeveloper(): Promise<{
  lineUserId: string;
  profile: DeveloperProfile;
}> {
  const profile = await getDeveloperMe();
  if (!profile.isDeveloper) {
    throw new Response("Forbidden", { status: 403 });
  }
  return { lineUserId: profile.lineUserId, profile };
}

export async function setOwnUsageTier(usageTier: unknown): Promise<DeveloperProfile> {
  const { lineUserId, profile } = await requireDeveloper();
  const tier = String(usageTier ?? "").trim().toLowerCase();
  if (!VALID_TIERS.has(tier as UsageTier)) {
    throw new Response("invalid_usage_tier", { status: 400 });
  }

  const admin = createAdminClient();
  const { data, error } = await admin
    .from("line_user_profiles")
    .upsert(
      {
        line_user_id: lineUserId,
        is_developer: true,
        usage_tier: tier,
        updated_at: new Date().toISOString(),
      },
      { onConflict: "line_user_id" },
    )
    .select("is_developer,usage_tier")
    .single();

  if (error) {
    throw new Response(error.message, { status: 400 });
  }

  console.info("developer_set_tier", {
    lineUserId,
    usageTier: tier,
    previousTier: profile.usageTier,
  });

  return {
    lineUserId,
    isDeveloper: Boolean(data.is_developer),
    usageTier: normalizeTier(data.usage_tier),
  };
}

export async function listMonthlyReportsForTenant(
  tenantType: string,
  tenantId: string,
): Promise<{ tenantType: string; tenantId: string; reports: MonthlyReportListItem[] }> {
  const { supabase } = await resolveSessionLineUserId();
  await requireDeveloper();
  await assertTenantAccess(supabase, tenantType, tenantId);

  const admin = createAdminClient();
  const { data, error } = await admin
    .from("monthly_report_artifacts")
    .select("period_start,period_end,status,prepared_at")
    .eq("tenant_type", tenantType)
    .eq("tenant_id", tenantId)
    .order("period_start", { ascending: false });

  if (error) {
    throw new Response(error.message, { status: 400 });
  }

  const reports: MonthlyReportListItem[] = (data ?? []).map((row) => ({
    periodStart: String(row.period_start).slice(0, 10),
    periodEnd: String(row.period_end).slice(0, 10),
    status: String(row.status),
    preparedAt: row.prepared_at ? String(row.prepared_at) : null,
  }));

  return { tenantType, tenantId, reports };
}

export async function deleteMonthlyReportForTenant(input: {
  tenantType: string;
  tenantId: string;
  periodStart: string;
}): Promise<{ deleted: true; tenantType: string; tenantId: string; periodStart: string }> {
  const { tenantType, tenantId, periodStart } = input;
  if (!/^\d{4}-\d{2}-\d{2}$/.test(periodStart)) {
    throw new Response("invalid_period_start", { status: 400 });
  }

  const { supabase, lineUserId } = await resolveSessionLineUserId();
  await requireDeveloper();
  await assertTenantAccess(supabase, tenantType, tenantId);

  const admin = createAdminClient();
  const { data: artifact, error: fetchError } = await admin
    .from("monthly_report_artifacts")
    .select("id,storage_path")
    .eq("tenant_type", tenantType)
    .eq("tenant_id", tenantId)
    .eq("period_start", periodStart)
    .maybeSingle();

  if (fetchError) {
    throw new Response(fetchError.message, { status: 400 });
  }
  if (!artifact) {
    throw new Response("not_found", { status: 404 });
  }

  const storagePath = artifact.storage_path as string | null;
  if (storagePath && !storagePath.startsWith("memory:")) {
    const { error: removeError } = await admin.storage
      .from("monthly-reports")
      .remove([storagePath]);
    if (removeError) {
      console.warn("developer_delete_report_storage_failed", {
        lineUserId,
        tenantType,
        tenantId,
        periodStart,
        message: removeError.message,
      });
    }
  }

  const { error: deleteError } = await admin
    .from("monthly_report_artifacts")
    .delete()
    .eq("tenant_type", tenantType)
    .eq("tenant_id", tenantId)
    .eq("period_start", periodStart);

  if (deleteError) {
    throw new Response(deleteError.message, { status: 400 });
  }

  console.info("developer_delete_report", {
    lineUserId,
    tenantType,
    tenantId,
    periodStart,
  });

  return { deleted: true, tenantType, tenantId, periodStart };
}
