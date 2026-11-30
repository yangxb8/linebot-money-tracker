/**
 * web.api.developer_tier
 */
import { beforeEach, describe, expect, it, vi } from "vitest";

const setOwnUsageTier = vi.fn();

vi.mock("@/lib/developer/server", () => ({
  setOwnUsageTier: (...args: unknown[]) => setOwnUsageTier(...args),
}));

import { PUT } from "@/app/api/developer/tier/route";

describe("developer tier API", () => {
  beforeEach(() => {
    setOwnUsageTier.mockReset();
  });

  it("updates own tier", async () => {
    setOwnUsageTier.mockResolvedValue({
      lineUserId: "U1",
      isDeveloper: true,
      usageTier: "paid",
    });
    const res = await PUT(
      new Request("http://localhost/api/developer/tier", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ usageTier: "paid" }),
      }),
    );
    expect(res.status).toBe(200);
    await expect(res.json()).resolves.toEqual({
      lineUserId: "U1",
      usageTier: "paid",
    });
    expect(setOwnUsageTier).toHaveBeenCalledWith("paid");
  });

  it("rejects isDeveloper body field", async () => {
    const res = await PUT(
      new Request("http://localhost/api/developer/tier", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ usageTier: "paid", isDeveloper: true }),
      }),
    );
    expect(res.status).toBe(400);
    expect(setOwnUsageTier).not.toHaveBeenCalled();
  });

  it("returns 403 for non-developers", async () => {
    setOwnUsageTier.mockRejectedValue(new Response("Forbidden", { status: 403 }));
    const res = await PUT(
      new Request("http://localhost/api/developer/tier", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ usageTier: "paid" }),
      }),
    );
    expect(res.status).toBe(403);
  });

  it("returns 400 for invalid tier from server", async () => {
    setOwnUsageTier.mockRejectedValue(new Response("invalid_usage_tier", { status: 400 }));
    const res = await PUT(
      new Request("http://localhost/api/developer/tier", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ usageTier: "gold" }),
      }),
    );
    expect(res.status).toBe(400);
  });
});
