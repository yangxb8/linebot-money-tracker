/**
 * web.api.developer_me
 */
import { beforeEach, describe, expect, it, vi } from "vitest";

const getDeveloperMe = vi.fn();

vi.mock("@/lib/developer/server", () => ({
  getDeveloperMe: (...args: unknown[]) => getDeveloperMe(...args),
}));

import { GET } from "@/app/api/developer/me/route";

describe("developer me API", () => {
  beforeEach(() => {
    getDeveloperMe.mockReset();
  });

  it("returns developer profile", async () => {
    getDeveloperMe.mockResolvedValue({
      lineUserId: "U1",
      isDeveloper: true,
      usageTier: "free",
    });
    const res = await GET();
    expect(res.status).toBe(200);
    await expect(res.json()).resolves.toEqual({
      lineUserId: "U1",
      isDeveloper: true,
      usageTier: "free",
    });
  });

  it("returns isDeveloper false for non-developers", async () => {
    getDeveloperMe.mockResolvedValue({
      lineUserId: "U2",
      isDeveloper: false,
      usageTier: "free",
    });
    const res = await GET();
    expect(res.status).toBe(200);
    const body = await res.json();
    expect(body.isDeveloper).toBe(false);
  });

  it("returns 401 when unauthorized", async () => {
    getDeveloperMe.mockRejectedValue(new Response("Unauthorized", { status: 401 }));
    const res = await GET();
    expect(res.status).toBe(401);
  });
});
