import { describe, expect, it } from "vitest";
import { isTailscalePage } from "./public-address";

describe("isTailscalePage", () => {
  it("takes Tailscale's page for allowing Funnel", () => {
    expect(isTailscalePage("https://login.tailscale.com/f/funnel?node=abc123")).toBe(true);
  });

  it("takes nothing else", () => {
    for (const link of [
      "",
      "http://login.tailscale.com/f/funnel?node=abc",
      "https://login.tailscale.com.example.org/f/funnel?node=abc",
      "https://example.org/?https://login.tailscale.com/f/funnel?node=abc",
      "https://login.tailscale.com/f/funnel?node=abc\" onclick=\"x",
      "javascript:alert(1)//https://login.tailscale.com/f/funnel?node=a",
    ]) {
      expect(isTailscalePage(link)).toBe(false);
    }
  });
});
