/** A stopped server is not a moved deployment.
 *
 *  The boundary reloads the tab once when a pane's dynamic import fails,
 *  because after a deploy the only cure is to load the new build. The
 *  pattern that decided this included a bare `Failed to fetch`, which is
 *  what a browser says for any request it could not make, so a stopped
 *  ResearchTex reloaded the tab onto the browser's own error page and took the
 *  editor with it. That is R-040, and R-123 is what makes it worse: four
 *  minutes earlier the app had promised that what you type is kept here
 *  until it reconnects.
 */
import { describe, expect, test } from "vitest";
import {
  chunkUrlIn, freshAfterFailure, probeChunk, reloadAfterProbe, worthReloading,
} from "./boundary-cause";

const MOVED = new Error(
  "Failed to fetch dynamically imported module: http://127.0.0.1:8450/assets/Chat-9f2b.js",
);
const FIREFOX = new Error("error loading dynamically imported module");
const SAFARI = new Error("Importing a module script failed.");
const ANY_REQUEST = new TypeError("Failed to fetch");
const ORDINARY = new Error("Cannot read properties of undefined (reading 'map')");

describe("whether reloading can help", () => {
  test("a module the server no longer has is worth a reload", () => {
    expect(worthReloading(MOVED, "live")).toBe(true);
    expect(worthReloading(FIREFOX, "live")).toBe(true);
    expect(worthReloading(SAFARI, "live")).toBe(true);
  });

  test("a bare failed fetch is not a moved deployment", () => {
    // This is the one that cost the editor. Every request to a server that
    // has stopped says exactly this, and none of them is a chunk.
    expect(worthReloading(ANY_REQUEST, "live")).toBe(false);
    expect(worthReloading(ANY_REQUEST, "offline")).toBe(false);
  });

  test("not while the socket already says the server is not answering", () => {
    expect(worthReloading(MOVED, "offline")).toBe(false);
  });

  test("still worth it while the socket is only reconnecting", () => {
    expect(worthReloading(MOVED, "connecting")).toBe(true);
  });

  test("an ordinary programming mistake is never reloaded away", () => {
    expect(worthReloading(ORDINARY, "live")).toBe(false);
  });
});

describe("the module a message names", () => {
  test("is found where the browser puts it", () => {
    expect(chunkUrlIn(MOVED.message)).toBe(
      "http://127.0.0.1:8450/assets/Chat-9f2b.js",
    );
  });

  test("is empty when the message names none", () => {
    expect(chunkUrlIn(ANY_REQUEST.message)).toBe("");
    expect(chunkUrlIn(SAFARI.message)).toBe("");
  });

  test("does not swallow the punctuation after it", () => {
    expect(chunkUrlIn("failed (http://x/a.js).")).toBe("http://x/a.js");
  });
});

describe("asking for the chunk before reloading", () => {
  // The laptop's collaborators chip failed ten times from 8 to 17 November
  // 2026 with its network down and the socket still saying live, and each
  // failure reloaded the tab onto nothing.
  const answering = (status: number) =>
    (async () => new Response(null, { status })) as unknown as typeof fetch;
  const dropped = (async () => {
    throw new TypeError("Failed to fetch");
  }) as unknown as typeof fetch;

  test("a 404 is a moved deployment and reloads", async () => {
    const answer = await probeChunk(MOVED.message, answering(404));
    expect(answer).toBe(404);
    expect(reloadAfterProbe(answer)).toBe(true);
  });

  test("a chunk that is there after all reloads, since the server answers", async () => {
    expect(reloadAfterProbe(await probeChunk(MOVED.message, answering(200)))).toBe(true);
  });

  test("a request that cannot be made does not reload", async () => {
    const answer = await probeChunk(MOVED.message, dropped);
    expect(answer).toBe("unreachable");
    expect(reloadAfterProbe(answer)).toBe(false);
  });

  test("a message with no chunk in it reloads as before", async () => {
    const answer = await probeChunk(SAFARI.message, dropped);
    expect(answer).toBe("none");
    expect(reloadAfterProbe(answer)).toBe(true);
  });

  test("the probe asks past the cache, for headers only", async () => {
    let seen: RequestInit | undefined;
    let url = "";
    const spy = (async (input: string, init?: RequestInit) => {
      url = input;
      seen = init;
      return new Response(null, { status: 404 });
    }) as unknown as typeof fetch;
    await probeChunk(MOVED.message, spy);
    expect(url).toBe("http://127.0.0.1:8450/assets/Chat-9f2b.js");
    expect(seen).toEqual({ method: "HEAD", cache: "no-store" });
  });
});

describe("loading a chunk again after it failed", () => {
  const URL = "https://100.76.35.76:8450/assets/Collaborators-fzFzlrNV.js";
  const failure = (url: string) =>
    Promise.reject(new TypeError(`Failed to fetch dynamically imported module: ${url}`));

  test("the first attempt is the bundle's own, and a retry asks for the URL afresh", async () => {
    const asked: string[] = [];
    let bundle = 0;
    let network = false;
    const load = freshAfterFailure(
      () => {
        bundle += 1;
        return failure(URL);
      },
      (url) => {
        asked.push(url);
        return network ? Promise.resolve("loaded") : failure(url);
      },
    );
    await expect(load()).rejects.toThrow(URL);
    await expect(load()).rejects.toThrow("retry=1");
    network = true;
    await expect(load()).resolves.toBe("loaded");
    expect(bundle).toBe(1);
    expect(asked).toEqual([`${URL}?retry=1`, `${URL}?retry=2`]);
  });

  test("a failure that names no URL is retried the bundle's way", async () => {
    let bundle = 0;
    const load = freshAfterFailure(
      () => {
        bundle += 1;
        return Promise.reject(new Error("Importing a module script failed."));
      },
      () => Promise.reject(new Error("not asked")),
    );
    await expect(load()).rejects.toThrow("module script");
    await expect(load()).rejects.toThrow("module script");
    expect(bundle).toBe(2);
  });
});
