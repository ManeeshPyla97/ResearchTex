import { useEffect, useRef, useState, type DragEvent, type KeyboardEvent, type MouseEvent, type ReactNode } from "react";

import api, { type ProjectFolder, type ProjectSummary } from "../api";
import type { Arranged } from "../project-filter";
import { tabStopFor } from "../tree";
import { Button, IconButton } from "../ui/Button";
import { Field } from "../ui/controls";
import { FolderIcon, MoreIcon, ShareIcon } from "../ui/icons";
import { folderCount, PROJECT_DRAG } from "./ProjectFolders";

/** Why a tile has no page, in its words. The route says which of the two
 *  it is; anything else, a page `pdftocairo` refused among them, is the
 *  first. */
async function noPageWords(id: string): Promise<string> {
  try {
    const answer = await fetch(api.firstPageUrl(id), { credentials: "same-origin" });
    const body = await answer.json().catch(() => ({}));
    return String(body.detail ?? "").includes("pdftocairo") ? "No picture of the page" : "Not built yet";
  } catch {
    return "Not built yet";
  }
}

/** The top of a project's first page, or a quiet place where it would be.
 *  Lazy, so a long list asks only for the tiles on screen, and redrawn by
 *  the browser's own revalidation when a build changes the PDF: the route
 *  answers with an ETag and `no-cache`. */
function Page({ id, missing }: { id: string; missing: boolean }) {
  const [none, setNone] = useState<string | null>(missing ? "This folder is no longer there" : null);
  if (none) {
    return (
      <div className="nx-tile-page nx-tile-page-none" data-testid="tile-no-page">
        <span>{none}</span>
      </div>
    );
  }
  return (
    <div className="nx-tile-page">
      <img
        src={api.firstPageUrl(id)}
        alt=""
        loading="lazy"
        draggable={false}
        data-testid="tile-page"
        onError={() => void noPageWords(id).then(setNone)}
      />
    </div>
  );
}

export type TileActions = {
  onOpen: (project: ProjectSummary) => void;
  onOpenFolder: (folder: ProjectFolder) => void;
  onShare: (project: ProjectSummary) => void;
  onMore: (project: ProjectSummary, button: HTMLElement, event?: MouseEvent) => void;
  onFolderMore: (folder: ProjectFolder, button: HTMLElement, event?: MouseEvent) => void;
  /** What a tile says under its name: the date, or the state's words. */
  when: (project: ProjectSummary) => string;
  /** The folder's name before the date while finding or put away. */
  prefix: (project: ProjectSummary) => string;
  /** What replaces a tile's date line, such as Delete's question. */
  confirm: (project: ProjectSummary) => ReactNode;
  marks: (project: ProjectSummary) => string[];
  menuFor: string | null;
  draggable: boolean;
  dragging: string | null;
  dropOn: string | null;
  onDragStart: (project: ProjectSummary, event: DragEvent) => void;
  onDragEnd: () => void;
  onDragOverFolder: (folder: ProjectFolder, event: DragEvent) => void;
  onDragLeaveFolder: (event: DragEvent<HTMLElement>) => void;
  onDropOnFolder: (folder: ProjectFolder, event: DragEvent) => void;
  /** The folder whose name is a field, as on its line in the list. */
  naming: { id: string; text: string } | null;
  onNaming: (text: string) => void;
  onNamed: () => void;
  onNamingCancel: () => void;
  locked: boolean;
  /** Share is offered on the projects view only, as on a row. */
  canShare: boolean;
  /** A trashed project's tile does not open, as its row does not. */
  opens: boolean;
};

/** Where a tile is in the grid, to move by the arrows: the columns the
 *  grid has right now, read from the grid itself. */
function columns(grid: HTMLElement | null): number {
  if (!grid) return 1;
  const template = getComputedStyle(grid).gridTemplateColumns;
  return Math.max(1, template.split(" ").filter(Boolean).length);
}

export function tileAfterKey(order: string[], at: string, key: string, cols: number): string | null {
  const index = order.indexOf(at);
  if (index < 0) return null;
  const to = {
    ArrowRight: index + 1,
    ArrowLeft: index - 1,
    ArrowDown: index + cols,
    ArrowUp: index - cols,
    Home: 0,
    End: order.length - 1,
  }[key];
  return to === undefined || to < 0 || to >= order.length ? null : order[to];
}

/** The tile view: each project as the top of its first page, each folder
 *  as its projects' pages stacked, in the one order the list uses.
 *
 *  A tile is a row's card with the page above its name; a folder's tile
 *  has no card, as a folder's line has none. The grid is one Tab stop and
 *  the arrows move through it in both directions; Enter opens a project
 *  or a folder. */
export function ProjectTiles({ items, actions }: { items: Arranged<ProjectSummary>[]; actions: TileActions }) {
  const grid = useRef<HTMLDivElement | null>(null);
  const [focusId, setFocusId] = useState<string | null>(null);
  const idOf = (item: Arranged<ProjectSummary>) =>
    item.kind === "folder" ? `folder:${item.folder.id}` : item.project.id;
  const order = items
    .filter((item) => item.kind === "folder" || (!item.project.missing && actions.opens))
    .map(idOf);
  const tabStop = actions.locked ? null : tabStopFor([focusId, order[0]], new Set(order));
  useEffect(() => {
    if (focusId && !order.includes(focusId)) setFocusId(null);
  }, [focusId, order]);
  const keys = (event: KeyboardEvent<HTMLElement>, id: string, open: () => void) => {
    if (event.target !== event.currentTarget || actions.locked) return;
    const next = tileAfterKey(order, id, event.key, columns(grid.current));
    if (next) {
      event.preventDefault();
      setFocusId(next);
      grid.current?.querySelector<HTMLElement>(`[data-tile-id="${CSS.escape(next)}"]`)?.focus();
      return;
    }
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      open();
    }
  };
  return (
    <div ref={grid} className="nx-tiles" data-testid="project-tiles">
      {items.map((item) => {
        if (item.kind === "folder") {
          const { folder, projects } = item;
          const id = idOf(item);
          const dropping = actions.dropOn === folder.id;
          const menuOpen = actions.menuFor === id;
          return (
            <div
              key={id}
              role="button"
              tabIndex={tabStop === id ? 0 : -1}
              aria-label={`${folder.name}, ${folderCount(projects.length)}`}
              data-testid="folder-tile"
              data-tile-id={id}
              data-folder-id={folder.id}
              data-drop={dropping ? "" : undefined}
              className="nx-tile nx-tile-folder nx-project-row group"
              onFocus={(event) => event.target === event.currentTarget && setFocusId(id)}
              onClick={(event) => {
                if ((event.target as HTMLElement).closest("button, input")) return;
                actions.onOpenFolder(folder);
              }}
              onContextMenu={(event) => {
                if ((event.target as HTMLElement).closest("button")) return;
                event.preventDefault();
                const button = event.currentTarget.querySelector<HTMLElement>('[data-testid="folder-more"]');
                if (button) actions.onFolderMore(folder, button, event);
              }}
              onKeyDown={(event) => keys(event, id, () => actions.onOpenFolder(folder))}
              onDragOver={(event) => actions.onDragOverFolder(folder, event)}
              onDragLeave={actions.onDragLeaveFolder}
              onDrop={(event) => actions.onDropOnFolder(folder, event)}
            >
              <div className="nx-tile-stack" aria-hidden="true">
                {projects.slice(0, 3).map((project, index) => (
                  <div key={project.id} className="nx-tile-sheet" data-depth={index}>
                    {project.missing ? <div className="nx-tile-blank" /> : (
                      <img src={api.firstPageUrl(project.id)} alt="" loading="lazy" draggable={false}
                        onError={(event) => { event.currentTarget.style.visibility = "hidden"; }} />
                    )}
                  </div>
                ))}
              </div>
              <div className="nx-tile-name">
                <FolderIcon size={15} className="nx-folder-glyph" />
                {actions.naming?.id === folder.id ? (
                  <Field
                    autoFocus
                    frameClassName="nx-folder-name-field"
                    aria-label="The folder's name"
                    data-testid="folder-rename"
                    value={actions.naming.text}
                    maxLength={80}
                    onFocus={(event) => event.currentTarget.select()}
                    onChange={(event) => actions.onNaming(event.target.value)}
                    onBlur={actions.onNamed}
                    onClick={(event) => event.stopPropagation()}
                    onKeyDown={(event) => {
                      event.stopPropagation();
                      if (event.key === "Enter") (event.target as HTMLInputElement).blur();
                      if (event.key === "Escape") actions.onNamingCancel();
                    }}
                  />
                ) : (
                  <span className="min-w-0 truncate" data-testid="folder-name">{folder.name}</span>
                )}
              </div>
              <div className="nx-tile-meta">
                {dropping ? (
                  <span className="nx-folder-say" data-testid="folder-drop-say">Drop to put it in {folder.name}</span>
                ) : (
                  <>
                    <span className="nx-tile-count" data-testid="folder-count">{folderCount(projects.length)}</span>
                    <span className="nx-row-actions nx-tile-actions" data-always={menuOpen ? "" : undefined}>
                      <IconButton
                        size="sm"
                        label="More"
                        title="Rename, start a project in it, or remove it"
                        data-testid="folder-more"
                        aria-haspopup="menu"
                        aria-expanded={menuOpen}
                        on={menuOpen}
                        onClick={(event) => actions.onFolderMore(folder, event.currentTarget)}
                      >
                        <MoreIcon size={16} />
                      </IconButton>
                    </span>
                  </>
                )}
              </div>
            </div>
          );
        }
        const { project } = item;
        const id = project.id;
        const opens = actions.opens && !project.missing && !actions.locked;
        const menuOpen = actions.menuFor === id;
        const confirm = actions.confirm(project);
        const prefix = actions.prefix(project);
        return (
          <div
            key={project.path}
            role={opens ? "button" : undefined}
            tabIndex={opens ? (tabStop === id ? 0 : -1) : undefined}
            aria-label={project.name}
            data-testid="project-tile"
            data-tile-id={id}
            data-project-id={id}
            draggable={actions.draggable && !project.missing}
            data-dragging={actions.dragging === id ? "" : undefined}
            className={`nx-tile nx-project-card nx-project-row group ${opens ? "cursor-pointer" : ""} ${actions.locked ? "opacity-40" : ""}`}
            onFocus={(event) => event.target === event.currentTarget && setFocusId(id)}
            onClick={(event) => {
              if ((event.target as HTMLElement).closest("button, input")) return;
              if (opens) actions.onOpen(project);
            }}
            onContextMenu={(event) => {
              if (actions.locked || (event.target as HTMLElement).closest("button, input, a")) return;
              event.preventDefault();
              const button = event.currentTarget.querySelector<HTMLElement>('[data-testid="row-more"]');
              if (button) actions.onMore(project, button, event);
            }}
            onKeyDown={(event) => keys(event, id, () => opens && actions.onOpen(project))}
            onDragStart={(event) => actions.onDragStart(project, event)}
            onDragEnd={actions.onDragEnd}
          >
            <Page id={id} missing={project.missing} />
            <div className="nx-tile-name">
              <span className="min-w-0 truncate" data-testid="project-name">{project.name}</span>
            </div>
            <div className="nx-tile-meta">
              {confirm ?? (
                <>
                  {actions.marks(project).map((mark) => (
                    <span key={mark} className="nx-project-mark">
                      {mark === "shared" ? <ShareIcon size={12} /> : null}
                      {mark}
                    </span>
                  ))}
                  <span className="nx-tile-when tnum" data-testid="row-opened">
                    {prefix ? `${prefix} · ` : ""}{actions.when(project)}
                  </span>
                  <span className="nx-row-actions nx-tile-actions" data-always={menuOpen ? "" : undefined}>
                    {actions.canShare ? (
                      <Button size="inline" disabled={actions.locked || project.missing} data-testid="row-share"
                        onClick={() => actions.onShare(project)}>
                        Share
                      </Button>
                    ) : null}
                    <IconButton
                      size="sm"
                      label="More"
                      title="More for this project"
                      data-testid="row-more"
                      aria-haspopup="menu"
                      aria-expanded={menuOpen}
                      on={menuOpen}
                      disabled={actions.locked}
                      onClick={(event) => actions.onMore(project, event.currentTarget)}
                    >
                      <MoreIcon size={16} />
                    </IconButton>
                  </span>
                </>
              )}
            </div>
          </div>
        );
      })}
    </div>
  );
}

export { PROJECT_DRAG };
