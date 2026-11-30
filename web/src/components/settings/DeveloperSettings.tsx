"use client";

import { useCallback, useEffect, useState } from "react";
import { useLanguage } from "@/components/LanguageProvider";
import { useTenant } from "@/components/TenantProvider";
import {
  deleteDeveloperMonthlyReport,
  fetchDeveloperMe,
  fetchDeveloperMonthlyReports,
  setDeveloperTier,
} from "@/lib/developer/client";
import type { MonthlyReportListItem, UsageTier } from "@/lib/developer/types";

export function DeveloperSettings() {
  const { t } = useLanguage();
  const { selectedTenant } = useTenant();
  const [allowed, setAllowed] = useState<boolean | null>(null);
  const [usageTier, setUsageTier] = useState<UsageTier>("free");
  const [reports, setReports] = useState<MonthlyReportListItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [savingTier, setSavingTier] = useState(false);
  const [deletingKey, setDeletingKey] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tierSaved, setTierSaved] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const me = await fetchDeveloperMe();
      if (!me.isDeveloper) {
        setAllowed(false);
        setLoading(false);
        return;
      }
      setAllowed(true);
      setUsageTier(me.usageTier);
      if (selectedTenant) {
        const listed = await fetchDeveloperMonthlyReports(
          selectedTenant.tenantType,
          selectedTenant.tenantId,
        );
        setReports(listed.reports);
      } else {
        setReports([]);
      }
    } catch {
      setError("load_failed");
      setAllowed(false);
    } finally {
      setLoading(false);
    }
  }, [selectedTenant]);

  useEffect(() => {
    void load();
  }, [load]);

  async function handleSaveTier() {
    setSavingTier(true);
    setTierSaved(false);
    setError(null);
    try {
      const updated = await setDeveloperTier(usageTier);
      setUsageTier(updated.usageTier);
      setTierSaved(true);
    } catch {
      setError("save_failed");
    } finally {
      setSavingTier(false);
    }
  }

  async function handleDelete(report: MonthlyReportListItem) {
    if (!selectedTenant) return;
    const ok = window.confirm(
      t("settingsDeveloperDeleteConfirm").replace("{period}", report.periodStart),
    );
    if (!ok) return;
    setDeletingKey(report.periodStart);
    setError(null);
    try {
      await deleteDeveloperMonthlyReport({
        tenantType: selectedTenant.tenantType,
        tenantId: selectedTenant.tenantId,
        periodStart: report.periodStart,
      });
      setReports((prev) => prev.filter((r) => r.periodStart !== report.periodStart));
    } catch {
      setError("delete_failed");
    } finally {
      setDeletingKey(null);
    }
  }

  if (loading) {
    return <p className="text-sm text-gray-500">{t("loading")}</p>;
  }

  if (allowed === false) {
    return (
      <p className="rounded-xl border border-gray-200 bg-white p-4 text-sm text-gray-600">
        {t("settingsDeveloperForbidden")}
      </p>
    );
  }

  return (
    <div className="space-y-4">
      <section className="space-y-3 rounded-xl border border-gray-200 bg-white p-4">
        <div>
          <h2 className="text-sm font-medium text-gray-900">{t("settingsDeveloperTierTitle")}</h2>
          <p className="text-xs text-gray-500">{t("settingsDeveloperTierHint")}</p>
        </div>
        <div className="flex flex-col gap-2">
          <label className="flex items-center gap-2 text-sm text-gray-800">
            <input
              type="radio"
              name="usage-tier"
              checked={usageTier === "free"}
              onChange={() => setUsageTier("free")}
            />
            {t("settingsDeveloperTierFree")}
          </label>
          <label className="flex items-center gap-2 text-sm text-gray-800">
            <input
              type="radio"
              name="usage-tier"
              checked={usageTier === "paid"}
              onChange={() => setUsageTier("paid")}
            />
            {t("settingsDeveloperTierPaid")}
          </label>
        </div>
        <button
          type="button"
          onClick={() => void handleSaveTier()}
          disabled={savingTier}
          className="rounded-lg bg-gray-900 px-3 py-2 text-sm font-medium text-white disabled:opacity-50"
        >
          {savingTier ? t("saving") : t("budgetSave")}
        </button>
        {tierSaved ? (
          <p className="text-xs text-green-700">{t("settingsDeveloperTierSaved")}</p>
        ) : null}
      </section>

      <section className="space-y-3 rounded-xl border border-gray-200 bg-white p-4">
        <div>
          <h2 className="text-sm font-medium text-gray-900">
            {t("settingsDeveloperReportsTitle")}
          </h2>
          <p className="text-xs text-gray-500">{t("settingsDeveloperReportsHint")}</p>
        </div>
        {!selectedTenant ? (
          <p className="text-sm text-gray-500">{t("settingsDeveloperNoTenant")}</p>
        ) : reports.length === 0 ? (
          <p className="text-sm text-gray-500">{t("settingsDeveloperReportsEmpty")}</p>
        ) : (
          <ul className="divide-y divide-gray-100">
            {reports.map((report) => (
              <li
                key={report.periodStart}
                className="flex items-center justify-between gap-3 py-3"
              >
                <div>
                  <p className="text-sm font-medium text-gray-900">
                    {report.periodStart} → {report.periodEnd}
                  </p>
                  <p className="text-xs text-gray-500">{report.status}</p>
                </div>
                <button
                  type="button"
                  onClick={() => void handleDelete(report)}
                  disabled={deletingKey === report.periodStart}
                  className="rounded-lg border border-red-200 px-3 py-1.5 text-sm text-red-700 disabled:opacity-50"
                >
                  {deletingKey === report.periodStart ? t("deleting") : t("delete")}
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>

      {error ? <p className="text-sm text-red-600">{t("actionFailed")}</p> : null}
    </div>
  );
}
