import { describe, expect, it } from "vitest";
import { showDeveloperSettings } from "@/lib/developer/client";

describe("developer settings gate", () => {
  it("shows Developer link only for developers", () => {
    expect(showDeveloperSettings(true)).toBe(true);
    expect(showDeveloperSettings(false)).toBe(false);
  });
});
