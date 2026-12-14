/** Whether a project row matches what was typed into the filter.
 *
 *  Every word typed has to appear somewhere in the name or the path,
 *  case regardless, so `thesis 2027` finds the one thesis folder with
 *  that year in it and nothing typed matches everything.  Substrings, not
 *  fuzzy matching: a dozen rows is a list a person can read, and the
 *  filter is there to shorten it, not to guess. */
export function matches(
  project: { name: string; path: string },
  query: string,
): boolean {
  const words = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return true;
  const haystack = `${project.name}\n${project.path}`.toLowerCase();
  return words.every((word) => haystack.includes(word));
}

/** Six projects is where the list stops being something the eye takes in
 *  at once: it is when the filter appears and, on a wide enough window,
 *  when the ways in move beside the list rather than under it. One
 *  number, one rule. */
export const LONG_LIST = 6;

/** How the list is ordered.  `recent` is the order the server already
 *  answers in, most recently opened first and a tie by name then path
 *  (`Registry.list` in `nexttex/project.py`); `name` is alphabetical. */
export type SortKey = "recent" | "name";
export const SORT_KEYS: readonly SortKey[] = ["recent", "name"];

/** Where the choice is kept, per browser, beside the appearance keys. */
export const SORT_STORAGE = "nexttex.projects.sort";

/** A stored or hand-edited value to a key.  Anything that is not the one
 *  other choice is the default, so an older or garbled value cannot leave
 *  the list in no order at all. */
export function sortKeyFrom(raw: string | null | undefined): SortKey {
  return raw === "name" ? "name" : "recent";
}

/** Names compared the way a person reads them: case folded, accents
 *  ignored, and digits as numbers so `chapter-3` sits before `chapter-10`.
 *  One collator, made once; building it per comparison is the slow way
 *  to sort a list. */
const byName = new Intl.Collator(undefined, { sensitivity: "base", numeric: true });

/** The list in the chosen order.
 *
 *  `recent` returns the very array it was given: the server sorts by when
 *  each project was last opened, and handing React the same array keeps
 *  every row's identity quiet.  `name` is a sorted copy, path as the tie
 *  break so two projects called the same thing keep a stable order.  A
 *  missing folder's row sorts like any other; the list does not hide it
 *  at the bottom, since the row is how it is found again. */
export function sortProjects<T extends { name: string; path: string }>(
  projects: T[],
  key: SortKey,
): T[] {
  if (key !== "name") return projects;
  return [...projects].sort(
    (a, b) => byName.compare(a.name, b.name) || byName.compare(a.path, b.path),
  );
}

/** Filter, then sort: the one list the screen draws and the arrow keys
 *  walk, so a key pressed on a row lands where the eye expects. */
export function visibleProjects<T extends { name: string; path: string; state?: string }>(
  projects: T[],
  query: string,
  key: SortKey,
  view: ProjectView = "active",
): T[] {
  // The view first: the find field and the sort work inside whichever
  // list is showing, and the count in the header line counts the view.
  const inView = projects.filter((project) => (project.state ?? "active") === view);
  const kept = query.trim() ? inView.filter((project) => matches(project, query)) : inView;
  return sortProjects(kept, key);
}

/** A folder on the screen, for `arrange`: an id, a name, and when it was
 *  made, in seconds. */
export type FolderLike = { id: string; name: string; created: number };

/** One thing the list or the tiles draw: a project on its own, or a
 *  folder with its projects in order. `newest` is when the folder's most
 *  recently opened project was opened, or when it was made if it holds
 *  none. */
export type Arranged<T> =
  | { kind: "project"; project: T }
  | { kind: "folder"; folder: FolderLike; projects: T[]; newest: number };

type Arrangeable = { name: string; path: string; state?: string; folder?: string; lastOpened: number };

/** The one order the list and the tiles share.
 *
 *  Folders and loose projects take places in one order, not two sections:
 *  under Last opened a folder stands where its newest project would, and
 *  an empty one where it was made; under Name it goes by its own name.
 *  Its projects are in the same order inside it. Something typed in Find
 *  flattens the list to the projects that match, and the archive and the
 *  trash are always flat: a folder belongs to the projects view. A project
 *  naming a folder that is not in `folders` is loose. */
export function arrange<T extends Arrangeable>(
  projects: T[],
  folders: FolderLike[],
  query: string,
  key: SortKey,
  view: ProjectView = "active",
): Arranged<T>[] {
  const shown = visibleProjects(projects, query, key, view);
  if (view !== "active" || query.trim()) {
    return shown.map((project) => ({ kind: "project", project }));
  }
  const known = new Map(folders.map((folder) => [folder.id, folder]));
  const inside = new Map<string, T[]>(folders.map((folder) => [folder.id, []]));
  const items: Arranged<T>[] = [];
  for (const project of shown) {
    const into = project.folder ? inside.get(project.folder) : undefined;
    if (into) into.push(project);
    else items.push({ kind: "project", project });
  }
  for (const [id, members] of inside) {
    const folder = known.get(id)!;
    const newest = members.reduce((most, p) => Math.max(most, p.lastOpened), members.length ? 0 : folder.created);
    items.push({ kind: "folder", folder, projects: members, newest });
  }
  const nameOf = (item: Arranged<T>) => (item.kind === "folder" ? item.folder.name : item.project.name);
  const tieOf = (item: Arranged<T>) => (item.kind === "folder" ? item.folder.id : item.project.path);
  const when = (item: Arranged<T>) => (item.kind === "folder" ? item.newest : item.project.lastOpened);
  return items.sort((a, b) =>
    (key === "recent" ? when(b) - when(a) : 0) ||
    byName.compare(nameOf(a), nameOf(b)) ||
    byName.compare(tieOf(a), tieOf(b)));
}

/** Every project in the order the screen draws them, a closed folder's
 *  left out: the list the arrow keys walk. */
export function arrangedProjects<T>(items: Arranged<T>[], open: (id: string) => boolean = () => true): T[] {
  return items.flatMap((item) =>
    item.kind === "project" ? [item.project] : open(item.folder.id) ? item.projects : []);
}

/** Rows or tiles, kept per browser beside the sort. */
export type ProjectLayout = "list" | "tiles";
export const LAYOUT_STORAGE = "nexttex.projects.view";
export function layoutFrom(raw: string | null | undefined): ProjectLayout {
  return raw === "tiles" ? "tiles" : "list";
}

/** Which folders are open in the list, kept per browser as a JSON list
 *  of ids. Anything unreadable is none open. */
export const OPEN_FOLDERS_STORAGE = "nexttex.projects.openFolders";
export function openFoldersFrom(raw: string | null | undefined): Set<string> {
  try {
    const parsed = JSON.parse(raw ?? "[]");
    return new Set(Array.isArray(parsed) ? parsed.filter((id) => typeof id === "string") : []);
  } catch {
    return new Set();
  }
}

/** Which list the screen shows: the projects, the archived ones, or the
 *  trash.  A project's `state` names the view it belongs to. */
export type ProjectView = "active" | "archived" | "trashed";

/** How many projects each view would show. */
export function viewCounts<T extends { state?: string }>(projects: T[]): Record<ProjectView, number> {
  const counts: Record<ProjectView, number> = { active: 0, archived: 0, trashed: 0 };
  for (const project of projects) {
    const state = (project.state ?? "active") as ProjectView;
    counts[state in counts ? state : "active"] += 1;
  }
  return counts;
}
