import { diffArrays } from "diff";

const CRC_TABLE = Int32Array.from({ length: 256 }, (_, n) => {
  let c = n;
  for (let k = 0; k < 8; k += 1) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
  return c;
});

/** The checksum the server puts on each file a build read: CRC-32 of its
 *  UTF-8, which is `zlib.crc32` there. */
export function markOf(text: string): number {
  let crc = -1;
  for (const byte of new TextEncoder().encode(text)) crc = CRC_TABLE[(crc ^ byte) & 0xff] ^ (crc >>> 8);
  return (crc ^ -1) >>> 0;
}

/** The open files as one build read them. `awaited` holds the checksum of
 *  each file whose text here is not the one the build read. */
type Snapshot = { texts: Map<string, string>; awaited: Map<string, number> };

/** Where a line of the source the PDF was built from is now.
 *
 *  SyncTeX answers a double-click with a line of the source as it stood
 *  when the PDF on screen was built. Writing goes on while that PDF is up,
 *  so fifty lines added above a paragraph sent the jump fifty lines short,
 *  outside the forty the word search looks through, and it found nothing.
 *
 *  So the editor keeps the text of every open file as it stood when a
 *  build started, and when that build's PDF arrives the snapshot becomes
 *  the one the page on screen was built from. A line synctex names is
 *  carried from that text to the text in the editor now. A build whose
 *  PDF did not arrive, cancelled or kept from before, leaves the page's
 *  snapshot as it was.
 *
 *  The snapshot is taken when the server says a build started, a moment
 *  before it reads the files, so a keystroke in that moment is counted as
 *  after the build. That moves a line by the keystroke at most, and the
 *  word search either side of the line puts it right.
 *
 *  A file rewritten from outside the editor just before a build is the
 *  other way round. The event and the text come over two connections, and
 *  when the event won, the snapshot was the text from before the rewrite:
 *  line 11 of a new file was asked for as line 59 of the old one until the
 *  next build. So the event carries a checksum of each file as the build
 *  read it. A file here that does not match is waited for, and the text
 *  that does match replaces it in the snapshot when it arrives, during the
 *  build or after it. A file that never matches, because of that keystroke,
 *  keeps the text it had.
 *
 *  One snapshot per document. With two documents previewed, one snapshot
 *  for the project meant a build of the second replaced the text the
 *  first one's page was built from, and a jump from that page mapped its
 *  line through the wrong text.
 *
 *  A file opened after a build started is not in that build's snapshot,
 *  and the build a project starts as it opens starts before the editor
 *  has a single file. So the text a file had when it was opened stands in
 *  until a build that read it from the editor finishes: it is what was on
 *  disk, which is what the page on screen was built from. Without it a
 *  caret two new lines below a paragraph, with the first build of the
 *  session not yet back, was looked up as it stood, two lines off.
 */
export class BuildLines {
  private pending = new Map<string, Snapshot>();
  private shown = new Map<string, Snapshot>();
  /** The snapshot each document's page showed before the last one. */
  private before = new Map<string, Snapshot>();
  /** Each file's text as it was opened, for a page built before then. */
  private atOpen = new Map<string, string>();

  /** `path` was opened in the editor with this text. */
  opened(path: string, text: string): void {
    this.atOpen.set(path, text);
  }

  /** A build of `document` started: these are the files as they stand, and
   *  `marks` the checksum of each as the build read it. */
  started(document: string, texts: Map<string, string>, marks: Record<string, number> = {}): void {
    const awaited = new Map<string, number>();
    for (const [path, text] of texts) {
      const mark = marks[path];
      if (mark !== undefined && mark !== markOf(text)) awaited.set(path, mark);
    }
    this.pending.set(document, { texts, awaited });
  }

  /** Text reached the editor from outside it: a file a snapshot is waiting
   *  for is taken when it is the one the build read. */
  arrived(textOf: (path: string) => string | null): void {
    const read = new Map<string, { text: string; mark: number } | null>();
    for (const { texts, awaited } of [...this.pending.values(), ...this.shown.values()]) {
      for (const [path, mark] of awaited) {
        if (!read.has(path)) {
          const text = textOf(path);
          read.set(path, text === null ? null : { text, mark: markOf(text) });
        }
        const now = read.get(path);
        if (now?.mark !== mark) continue;
        texts.set(path, now.text);
        awaited.delete(path);
      }
    }
  }

  /** A build of `document` finished. Its PDF is the one on screen unless
   *  the build kept the last one that worked. */
  finished(document: string, kept: boolean): void {
    const built = this.pending.get(document);
    this.pending.delete(document);
    if (!kept && built) {
      const was = this.shown.get(document);
      if (was) this.before.set(document, was);
      else this.before.delete(document);
      this.shown.set(document, built);
    }
  }

  /** The text `document`'s PDF on screen was built from, when it is known. */
  builtText(document: string, path: string): string | undefined {
    return this.shown.get(document)?.texts.get(path) ?? this.atOpen.get(path);
  }

  /** `line` of the built text, as a line of `now`. */
  map(document: string, path: string, line: number, now: string): number {
    const built = this.builtText(document, path);
    return built === undefined ? line : mapLine(built, now, line);
  }

  /** The other way: a place in `now`, 1-based line and 0-based column, as
   *  a place in the text `document`'s page was built from, with that
   *  text's lines.
   *
   *  The flash after a build asks the forward search about the caret, and
   *  the forward search answers about the source as the build read it.
   *  The caret is where the writer is now, which is lines away after an
   *  Enter or a paste made while the build ran. */
  toBuilt(
    document: string, path: string, line: number, column: number, now: string,
  ): { lines: string[]; line: number; column: number } {
    const built = this.builtText(document, path) ?? now;
    const lines = built.split("\n");
    const at = mapLine(now, built, line);
    const was = now.split("\n")[line - 1] ?? "";
    return { lines, line: at, column: carryColumn(was, lines[at - 1] ?? "", column) };
  }

  /** The first column of `line` of the built text that the build before
   *  it set differently, or 0 when there is no build before it to ask.
   *  An agent's edit names its line and not where on it it wrote. */
  changedColumn(document: string, path: string, line: number): number {
    const built = this.builtText(document, path);
    const earlier = this.before.get(document)?.texts.get(path);
    if (built === undefined || earlier === undefined) return 0;
    const now = built.split("\n")[line - 1] ?? "";
    const was = earlier.split("\n")[mapLine(built, earlier, line) - 1] ?? "";
    let at = 0;
    while (at < now.length && at < was.length && now[at] === was[at]) at += 1;
    return at === now.length && at === was.length ? 0 : at;
  }
}

/** `column` of `from` as a column of `to`, the same line with an edit in
 *  it: kept before the edit, kept from the end after it, and at the edit's
 *  start inside it. */
export function carryColumn(from: string, to: string, column: number): number {
  if (from === to) return column;
  let head = 0;
  while (head < from.length && head < to.length && from[head] === to[head]) head += 1;
  if (column <= head) return column;
  let tail = 0;
  while (
    tail < from.length - head && tail < to.length - head
    && from[from.length - 1 - tail] === to[to.length - 1 - tail]
  ) tail += 1;
  if (column >= from.length - tail) return to.length - (from.length - column);
  return head;
}

/** Above this many changed lines on each side the diff is not worth its
 *  cost, and the line is placed in proportion instead. */
const DIFF_LIMIT = 4000;

/** `line` of `before`, 1-based, as a line of `after`.
 *
 *  A line that was changed in place maps to its own place; a line that
 *  was deleted maps to where it stood, the line after the lines before it.
 */
export function mapLine(before: string, after: string, line: number): number {
  if (before === after) return line;
  const a = before.split("\n");
  const b = after.split("\n");
  const index = Math.min(Math.max(line, 1), a.length) - 1;
  // The lines the two share at the top and at the bottom, which is all of
  // them but an edit's own, and all the search needs for most lines.
  let top = 0;
  while (top < a.length && top < b.length && a[top] === b[top]) top += 1;
  if (index < top) return index + 1;
  let bottom = 0;
  while (
    bottom < a.length - top && bottom < b.length - top
    && a[a.length - 1 - bottom] === b[b.length - 1 - bottom]
  ) bottom += 1;
  if (index >= a.length - bottom) return index - a.length + b.length + 1;
  const middleA = a.slice(top, a.length - bottom);
  const middleB = b.slice(top, b.length - bottom);
  const at = index - top;
  if (middleA.length > DIFF_LIMIT || middleB.length > DIFF_LIMIT) {
    return top + Math.round((at / Math.max(middleA.length, 1)) * middleB.length) + 1;
  }
  // Walk the diff of the middle, counting lines on both sides, until the
  // line is reached.
  let ia = 0;
  let ib = 0;
  const parts = diffArrays(middleA, middleB);
  for (let k = 0; k < parts.length; k += 1) {
    const part = parts[k];
    const count = part.count ?? part.value.length;
    if (part.removed) {
      if (at < ia + count) {
        // Replaced rather than deleted: a removal followed by an addition
        // is the same lines rewritten, and the line keeps its offset into
        // them while there are enough.
        const next = parts[k + 1];
        const added = next?.added ? (next.count ?? next.value.length) : 0;
        return top + ib + Math.min(at - ia, Math.max(added - 1, 0)) + 1;
      }
      ia += count;
    } else if (part.added) {
      ib += count;
    } else {
      if (at < ia + count) return top + ib + (at - ia) + 1;
      ia += count;
      ib += count;
    }
  }
  return top + ib + 1;
}
