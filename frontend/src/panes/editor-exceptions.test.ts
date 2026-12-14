/** What CodeMirror catches reaches the diagnostics log.
 *
 *  On 6 December 2026 the comments pane's dispatch failed inside the
 *  view's own update, a state an earlier update that failed half way
 *  leaves behind; that earlier failure was printed to the console and
 *  nowhere else, so the review could not name it. `editorExceptions`, in
 *  every editor's base extensions, records it as `editor`.
 */
import { afterEach, beforeAll, beforeEach, describe, expect, test, vi } from "vitest";
import { EditorState } from "@codemirror/state";
import { EditorView, ViewPlugin } from "@codemirror/view";
import { editorExceptions, viewExtensions } from "./editor-setup";
import { reset, snapshot } from "../errors";

// jsdom has no layout; nothing here is measured.
beforeAll(() => {
  const empty = { top: 0, left: 0, bottom: 0, right: 0, width: 0, height: 0 };
  Range.prototype.getClientRects = () =>
    ({ length: 0, item: () => null, [Symbol.iterator]: function* () {} }) as unknown as DOMRectList;
  Range.prototype.getBoundingClientRect = () => empty as DOMRect;
});

const throwing = ViewPlugin.define(() => ({
  update(update) {
    if (update.docChanged) throw new Error("a plugin failed half way");
  },
}));

describe("CodeMirror's caught exceptions", () => {
  beforeEach(reset);
  afterEach(() => vi.restoreAllMocks());

  test("are recorded for the diagnostics log as editor errors", () => {
    const printed = vi.spyOn(console, "error").mockImplementation(() => {});
    const view = new EditorView({
      state: EditorState.create({ doc: "text", extensions: [editorExceptions, throwing] }),
      parent: document.createElement("div"),
    });
    view.dispatch({ changes: { from: 4, insert: " more" } });
    view.destroy();
    const editor = snapshot().filter((entry) => entry.kind === "editor");
    expect(editor).toHaveLength(1);
    expect(editor[0].message).toBe("a plugin failed half way");
    expect(editor[0].stack).toContain("a plugin failed half way");
    expect(printed).toHaveBeenCalled();
  });

  test("are sunk by every editor, the read-only views included", () => {
    expect(viewExtensions()).toContain(editorExceptions);
  });
});
