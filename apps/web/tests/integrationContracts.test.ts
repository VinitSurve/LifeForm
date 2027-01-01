import { describe, expect, it, vi } from "vitest";
import { runWhatIfApi } from "../src/lib/apiClient";
import swCode from "../public/sw.js?raw";

describe("API integration & security boundaries", () => {
  it("sends Bearer token to What If API and surfaces backend error messages", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify({ message: "Authentication token expired." }), {
        status: 401,
        headers: { "Content-Type": "application/json" },
      })
    );

    await expect(
      runWhatIfApi({ scenario_type: "sugar_intake", mode: "evidence_based" }, "expired-jwt")
    ).rejects.toThrow("Authentication token expired.");

    expect(fetchSpy).toHaveBeenCalledWith(
      expect.stringContaining("/simulator/what-if"),
      expect.objectContaining({
        headers: expect.objectContaining({ Authorization: "Bearer expired-jwt" }),
      })
    );
    fetchSpy.mockRestore();
  });

  it("service worker explicitly bypasses /api/ and supabase.co so medical data is never cached", () => {
    expect(swCode).toContain('url.pathname.startsWith("/api/")');
    expect(swCode).toContain('url.hostname.includes("supabase.co")');
  });
});
