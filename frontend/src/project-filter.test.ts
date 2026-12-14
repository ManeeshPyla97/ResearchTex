import { describe, expect, it } from "vitest";

import {
  LONG_LIST, arrange, arrangedProjects, layoutFrom, matches, openFoldersFrom, sortKeyFrom, sortProjects, viewCounts, visibleProjects,
} from "./project-filter";
import { rowAfterKey } from "./project-row";

const thesis = { name: "thesis", path: "/home/d/writing/Thesis-2027" };

describe("the project filter", () => {
  it("matches nothing typed to everything", () => {
    expect(matches(thesis, "")).toBe(true);
    expect(matches(thesis, "   ")).toBe(true);
  });

  it("matches a word in the name or the path, case regardless", () => {
    expect(matches(thesis, "THE")).toBe(true);
    expect(matches(thesis, "writing")).toBe(true);
    expect(matches(thesis, "poster")).toBe(false);
  });

  it("wants every word, wherever each one lands", () => {
    expect(matches(thesis, "thesis 2027")).toBe(true);
    expect(matches(thesis, "thesis 2026")).toBe(false);
  });

  it("calls six a long list", () => {
    expect(LONG_LIST).toBe(6);
  });
});

const rows = [
  { id: "c10", name: "chapter-10", path: "/w/chapter-10", missing: false },
  { id: "b", name: "Banana", path: "/w/banana", missing: false },
  { id: "c3", name: "chapter-3", path: "/w/chapter-3", missing: true },
  { id: "a", name: "apple", path: "/w/apple", missing: false },
  { id: "z", name: "Zed", path: "/w/zed", missing: false },
  { id: "ae", name: "Ärger", path: "/w/aerger", missing: false },
  { id: "dup2", name: "notes", path: "/w/b/notes", missing: false },
  { id: "dup1", name: "notes", path: "/w/a/notes", missing: false },
];

describe("the project order", () => {
  it("hands back the server's order untouched for recent", () => {
    expect(sortProjects(rows, "recent")).toBe(rows);
  });

  it("sorts by name as a person reads names", () => {
    const names = sortProjects(rows, "name").map((row) => row.name);
    // Case folded: apple before Banana.  Accents ignored: Ärger among the
    // As.  Numeric: chapter-3 before chapter-10.  Equal names by path.
    expect(names).toEqual([
      "apple", "Ärger", "Banana", "chapter-3", "chapter-10", "notes", "notes", "Zed",
    ]);
    const notes = sortProjects(rows, "name").filter((row) => row.name === "notes");
    expect(notes.map((row) => row.id)).toEqual(["dup1", "dup2"]);
  });

  it("keeps a missing row where the order puts it, and never mutates", () => {
    const before = [...rows];
    const sorted = sortProjects(rows, "name");
    expect(sorted).not.toBe(rows);
    expect(rows).toEqual(before);
    expect(sorted[3].missing).toBe(true);
  });

  it("reads a stored value back to a key, defaulting to recent", () => {
    expect(sortKeyFrom("name")).toBe("name");
    expect(sortKeyFrom("recent")).toBe("recent");
    expect(sortKeyFrom("garbage")).toBe("recent");
    expect(sortKeyFrom(null)).toBe("recent");
    expect(sortKeyFrom(undefined)).toBe("recent");
  });

  it("filters and then sorts, and that is the order the arrows walk", () => {
    const shown = visibleProjects(rows, "chapter", "name");
    expect(shown.map((row) => row.id)).toEqual(["c3", "c10"]);
    const order = shown.filter((row) => !row.missing).map((row) => row.id);
    expect(order).toEqual(["c10"]);
    expect(rowAfterKey(order, "c10", "ArrowDown")).toBeNull();
    // Nothing typed keeps the input array for recent, so the rows keep
    // their identity across keystrokes that clear the box.
    expect(visibleProjects(rows, "  ", "recent")).toEqual(rows);
  });
});

describe("the three views", () => {
  const rows = [
    { name: "thesis", path: "/w/thesis" },
    { name: "aims", path: "/w/aims", state: "archived" as const },
    { name: "scratch", path: "/w/scratch", state: "trashed" as const },
    { name: "old aims", path: "/w/old-aims", state: "archived" as const },
  ];

  it("show only the projects in the view, and a row with no state is active", () => {
    expect(visibleProjects(rows, "", "name").map((r) => r.name)).toEqual(["thesis"]);
    expect(visibleProjects(rows, "", "name", "archived").map((r) => r.name)).toEqual(["aims", "old aims"]);
    expect(visibleProjects(rows, "", "name", "trashed").map((r) => r.name)).toEqual(["scratch"]);
  });

  it("find and sort work inside a view", () => {
    expect(visibleProjects(rows, "old", "name", "archived").map((r) => r.name)).toEqual(["old aims"]);
    expect(visibleProjects(rows, "aims", "name").map((r) => r.name)).toEqual([]);
  });

  it("count each view for its own header line", () => {
    expect(viewCounts(rows)).toEqual({ active: 1, archived: 2, trashed: 1 });
    expect(viewCounts([])).toEqual({ active: 0, archived: 0, trashed: 0 });
  });
});

describe("the arrangement of folders and projects", () => {
  const p = (name: string, lastOpened: number, folder = "", state = "active") =>
    ({ name, path: `/w/${name}`, lastOpened, folder, state });
  const papers = { id: "fpapers0000", name: "Papers", created: 5 };
  const grants = { id: "fgrants0000", name: "Grants", created: 6 };
  const empty = { id: "fempty00000", name: "Empty", created: 50 };
  const projects = [
    p("Thesis", 100),
    p("Conical", 90, papers.id),
    p("Methanol", 70, papers.id),
    p("Aims", 60, grants.id),
    p("Resume", 40),
    p("Old letter", 10, grants.id, "archived"),
  ];
  const label = (items: ReturnType<typeof arrange>) =>
    items.map((i) => (i.kind === "folder" ? `[${i.folder.name}: ${i.projects.map((x) => x.name).join(", ")}]` : i.project.name));

  it("puts a folder where its newest project would be, under Last opened", () => {
    expect(label(arrange(projects, [papers, grants], "", "recent"))).toEqual([
      "Thesis", "[Papers: Conical, Methanol]", "[Grants: Aims]", "Resume",
    ]);
  });

  it("puts an empty folder where it was made", () => {
    expect(label(arrange(projects, [papers, grants, empty], "", "recent"))).toEqual([
      "Thesis", "[Papers: Conical, Methanol]", "[Grants: Aims]", "[Empty: ]", "Resume",
    ]);
  });

  it("orders folders by their own names under Name, and their projects inside them", () => {
    expect(label(arrange(projects, [papers, grants], "", "name"))).toEqual([
      "[Grants: Aims]", "[Papers: Conical, Methanol]", "Resume", "Thesis",
    ]);
  });

  it("flattens to the matching projects while something is typed", () => {
    expect(label(arrange(projects, [papers, grants], "m", "recent"))).toEqual(["Methanol", "Aims", "Resume"]);
  });

  it("keeps the archive and the trash flat", () => {
    expect(label(arrange(projects, [papers, grants], "", "recent", "archived"))).toEqual(["Old letter"]);
  });

  it("reads a project naming a folder that is gone as loose", () => {
    expect(label(arrange(projects, [papers], "", "recent"))).toEqual([
      "Thesis", "[Papers: Conical, Methanol]", "Aims", "Resume",
    ]);
  });

  it("walks the projects in drawn order, leaving a closed folder's out", () => {
    const items = arrange(projects, [papers, grants], "", "recent");
    expect(arrangedProjects(items).map((x) => x.name)).toEqual(["Thesis", "Conical", "Methanol", "Aims", "Resume"]);
    expect(arrangedProjects(items, (id) => id !== papers.id).map((x) => x.name)).toEqual(["Thesis", "Aims", "Resume"]);
  });
});

describe("the screen's kept choices", () => {
  it("reads the view, list unless it says tiles", () => {
    expect(layoutFrom("tiles")).toBe("tiles");
    expect(layoutFrom("grid")).toBe("list");
    expect(layoutFrom(null)).toBe("list");
  });

  it("reads the open folders, and nothing from a garbled value", () => {
    expect([...openFoldersFrom('["fa", 3, "fb"]')]).toEqual(["fa", "fb"]);
    expect(openFoldersFrom("{not json").size).toBe(0);
    expect(openFoldersFrom('{"a": 1}').size).toBe(0);
    expect(openFoldersFrom(null).size).toBe(0);
  });
});
