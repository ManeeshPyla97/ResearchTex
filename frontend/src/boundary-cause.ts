/** Why the interface threw, and whether reloading can help.
 *
 *  A pane is a dynamic import. When a deploy replaces the built assets under
 *  a tab that is still open, the next pane it opens asks for a chunk that is
 *  no longer there, and the only cure is to reload onto the new build. That
 *  is what the boundary's reload is for and it is right.
 *
 *  It was matched with a pattern that included a bare `Failed to fetch`,
 *  which is what a browser says for *any* request it could not make,
 *  including every request to a server that has stopped. So a stopped
 *  ResearchTex was read as a moved deployment and the tab reloaded itself onto
 *  the browser's own error page, taking the editor and anything in it that
 *  had not reached the server. The Windows laptop watched that happen four
 *  minutes after the app had promised, in a tooltip, that what you type is
 *  kept here until it reconnects.
 *
 *  The two are separable. A moved deployment names the module it could not
 *  import; a dead server does not, and is already known about, because the
 *  document socket has gone offline.
 */

export type Connection = "live" | "connecting" | "offline";

/** The messages a browser gives for a module that is no longer on the
 *  server. Deliberately not a bare "Failed to fetch": every browser names
 *  the module when that is what happened. */
const MOVED_DEPLOYMENT =
  /dynamically imported module|Importing a module script failed|Loading chunk/i;

/** The URL out of "Failed to fetch dynamically imported module: <url>",
 *  which Chrome and Firefox both include. Empty when there is none. */
export function chunkUrlIn(message: string): string {
  const found = message.match(/https?:\/\/\S+/);
  return found ? found[0].replace(/[)\].,]+$/, "") : "";
}

/** A loader for a chunk that asks the network again after a failure.
 *
 *  A browser keeps a module import that failed: a second `import()` of
 *  the same URL rejects at once, with the same error and no request, which
 *  Chromium does to this day. So retrying `load` after the network came
 *  back could never succeed, and a chip that failed while a laptop woke
 *  from standby stayed missing until the page was reloaded. After a
 *  failure that names its URL, the next attempt imports that URL with a
 *  query of its own, which the browser treats as a module it has not seen.
 *  The shared chunks it imports keep their own URLs, so it shares the
 *  page's store and React with everything else. */
export function freshAfterFailure<T>(
  load: () => Promise<T>,
  importer: (url: string) => Promise<T>,
): () => Promise<T> {
  let failed = "";
  let attempt = 0;
  return () => {
    let trying: Promise<T>;
    if (failed) {
      attempt += 1;
      trying = importer(`${failed.split(/[?#]/)[0]}?retry=${attempt}`);
    } else {
      trying = load();
    }
    return trying.catch((error: unknown) => {
      const url = chunkUrlIn(String((error as Error)?.message ?? error));
      if (url) failed = url;
      throw error;
    });
  };
}

/**
 * Whether reloading is worth trying.
 *
 * `false` for anything the reload cannot fix, which is most things: the
 * reload costs the writer their editor, and getting it wrong once is worse
 * than never trying, because the page it reloads onto is the browser's
 * error screen.
 */
export function worthReloading(error: unknown, connection: Connection): boolean {
  const message = String((error as Error)?.message ?? error ?? "");
  if (!MOVED_DEPLOYMENT.test(message)) return false;
  // The server is already known to be unreachable, so this is not a
  // deployment that moved: it is a deployment that is not answering, and
  // the assets will be back when it is.
  if (connection === "offline") return false;
  return true;
}

/** What asking for the chunk itself said: an HTTP status, `"unreachable"`
 *  when the request could not be made at all, or `"none"` when the
 *  message names no chunk to ask for. */
export type ProbeAnswer = number | "unreachable" | "none";

/** Ask for the chunk the message names, past every cache.
 *
 *  A failed import says the same thing whether the file is gone from the
 *  server or the network dropped on the way to it, and the document socket
 *  takes up to a minute to notice a dead network. On the laptop, from 8 to
 *  17 November 2026, the collaborators chip failed to load ten times, every
 *  one of them while its network was down, and each reloaded the tab onto
 *  nothing. A server that answers at all, with the file or with a 404, is
 *  one a reload can reach; a request that cannot be made is not. */
export async function probeChunk(
  message: string,
  fetcher: typeof fetch = fetch,
): Promise<ProbeAnswer> {
  const url = chunkUrlIn(message);
  if (!url) return "none";
  try {
    const answer = await fetcher(url, { method: "HEAD", cache: "no-store" });
    return answer.status;
  } catch {
    return "unreachable";
  }
}

/** Whether a reload can help once the chunk has been asked for. */
export function reloadAfterProbe(answer: ProbeAnswer): boolean {
  return answer !== "unreachable";
}
