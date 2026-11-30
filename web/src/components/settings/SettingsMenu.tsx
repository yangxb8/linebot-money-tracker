"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useLanguage } from "@/components/LanguageProvider";
import { fetchDeveloperMe, showDeveloperSettings } from "@/lib/developer/client";
import type { MessageKey } from "@/lib/i18n/messages";

type SettingsItem = {
  href: string;
  labelKey: MessageKey;
  descriptionKey: MessageKey;
  developerOnly?: boolean;
};

const SETTINGS_ITEMS: SettingsItem[] = [
  {
    href: "/settings/categories",
    labelKey: "navCategories",
    descriptionKey: "settingsCategoriesHint",
  },
  {
    href: "/settings/fiscal-month",
    labelKey: "settingsFiscalMonth",
    descriptionKey: "settingsFiscalMonthHint",
  },
  {
    href: "/settings/bot-behavior",
    labelKey: "settingsBotBehavior",
    descriptionKey: "settingsBotBehaviorHint",
  },
  {
    href: "/settings/developer",
    labelKey: "settingsDeveloper",
    descriptionKey: "settingsDeveloperHint",
    developerOnly: true,
  },
];

export function visibleSettingsItems(isDeveloper: boolean): SettingsItem[] {
  return SETTINGS_ITEMS.filter(
    (item) => !item.developerOnly || showDeveloperSettings(isDeveloper),
  );
}

export function SettingsMenu() {
  const { t } = useLanguage();
  const [isDeveloper, setIsDeveloper] = useState(false);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const me = await fetchDeveloperMe();
        if (!cancelled) setIsDeveloper(Boolean(me.isDeveloper));
      } catch {
        if (!cancelled) setIsDeveloper(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  const items = visibleSettingsItems(isDeveloper);

  return (
    <div className="divide-y divide-gray-100 overflow-hidden rounded-xl border border-gray-200 bg-white">
      {items.map((item) => (
        <Link
          key={item.href}
          href={item.href}
          className="flex items-center justify-between gap-3 px-4 py-3 hover:bg-gray-50"
        >
          <div>
            <p className="text-sm font-medium text-gray-900">{t(item.labelKey)}</p>
            <p className="text-xs text-gray-500">{t(item.descriptionKey)}</p>
          </div>
          <span className="text-gray-400" aria-hidden>
            ›
          </span>
        </Link>
      ))}
    </div>
  );
}
