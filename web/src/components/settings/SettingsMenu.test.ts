import { describe, expect, it } from "vitest";
import { visibleSettingsItems } from "@/components/settings/SettingsMenu";

describe("SettingsMenu developer gate", () => {
  it("includes Developer link only when developer", () => {
    const forDev = visibleSettingsItems(true).map((i) => i.href);
    const forUser = visibleSettingsItems(false).map((i) => i.href);
    expect(forDev).toContain("/settings/developer");
    expect(forUser).not.toContain("/settings/developer");
  });
});
