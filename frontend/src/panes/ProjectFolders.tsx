import type { DragEvent, KeyboardEvent, MouseEvent } from "react";

import type { ProjectFolder } from "../api";
import { ChevronDownIcon, ChevronRightIcon, FolderIcon, MoreIcon } from "../ui/icons";
import { IconButton } from "../ui/Button";
import { Field } from "../ui/controls";

/** How many projects a folder holds, in the line's words. */
export function folderCount(count: number): string {
  if (!count) return "No projects";
  return count === 1 ? "1 project" : `${count} projects`;
}

/** The first "New folder" name not already taken, whatever its case:
 *  "New folder", then "New folder 2", and so on. Two folders never share
 *  a name, so the one New folder makes must not either. */
export function newFolderName(folders: { name: string }[]): string {
  const taken = new Set(folders.map((folder) => folder.name.toLocaleLowerCase()));
  if (!taken.has("new folder")) return "New folder";
  let n = 2;
  while (taken.has(`new folder ${n}`)) n += 1;
  return `New folder ${n}`;
}

/** What dragging a project carries, so a drop elsewhere on the page is
 *  not mistaken for one. */
export const PROJECT_DRAG = "application/x-nexttex-project";

/** Whether a dragleave leaves the element itself, not one of its own
 *  children: moving from a line onto its name fires one, and treating
 *  that as leaving made the drop target flicker as the pointer crossed
 *  the line's words. */
export function leftFor(event: DragEvent<HTMLElement>): boolean {
  const to = event.relatedTarget as Node | null;
  return !to || !event.currentTarget.contains(to);
}

/** A folder's line in the list.
 *
 *  A line on the screen's ground, not a card: a container drawn as a card
 *  reads as one more document. A chevron, the folder, its name and how
 *  many projects it holds, and at its end the date of its newest project,
 *  which gives way to its More button under the pointer or focus as a
 *  row's date gives way to its actions. Its projects follow it, indented,
 *  drawn by the list. A press, Enter or Space opens and closes it; the
 *  right and left arrows do the same, as in a tree. While a project is
 *  dragged over it, the line takes the hint's wash and edge and says what
 *  a drop does (the style guide's drop target). */
export function FolderLine({
  folder,
  count,
  when,
  open,
  tabIndex,
  naming,
  menuOpen,
  dropping,
  onToggle,
  onKeyDown,
  onFocus,
  onMore,
  onNaming,
  onNamed,
  onNamingCancel,
  onDragOver,
  onDragLeave,
  onDrop,
}: {
  folder: ProjectFolder;
  count: number;
  when: string;
  open: boolean;
  tabIndex?: number;
  /** The name as typed while it is a field, or null. */
  naming: string | null;
  menuOpen: boolean;
  /** A dragged project is over this line. */
  dropping: boolean;
  onToggle: () => void;
  onKeyDown: (event: KeyboardEvent<HTMLDivElement>) => void;
  onFocus: () => void;
  onMore: (button: HTMLElement, event?: MouseEvent) => void;
  onNaming: (text: string) => void;
  onNamed: () => void;
  onNamingCancel: () => void;
  onDragOver: (event: DragEvent<HTMLDivElement>) => void;
  onDragLeave: (event: DragEvent<HTMLDivElement>) => void;
  onDrop: (event: DragEvent<HTMLDivElement>) => void;
}) {
  return (
    <div
      role="button"
      aria-expanded={open}
      aria-label={`${folder.name}, ${folderCount(count)}`}
      tabIndex={tabIndex}
      data-testid="folder-line"
      data-folder-id={folder.id}
      data-project-id={`folder:${folder.id}`}
      data-drop={dropping ? "" : undefined}
      className="nx-project-row nx-folder-line group"
      onFocus={(event) => {
        if (event.target === event.currentTarget) onFocus();
      }}
      onClick={(event) => {
        if ((event.target as HTMLElement).closest("button, input")) return;
        onToggle();
      }}
      onContextMenu={(event) => {
        if ((event.target as HTMLElement).closest("button, input, textarea, a")) return;
        event.preventDefault();
        const button = event.currentTarget.querySelector<HTMLElement>('[data-testid="folder-more"]');
        if (button) onMore(button, event);
      }}
      onKeyDown={(event) => {
        if (event.target !== event.currentTarget) return;
        onKeyDown(event);
      }}
      onDragOver={onDragOver}
      onDragLeave={onDragLeave}
      onDrop={onDrop}
    >
      <span className="nx-folder-chevron" aria-hidden="true">
        {open ? <ChevronDownIcon size={12} /> : <ChevronRightIcon size={12} />}
      </span>
      <FolderIcon size={16} className="nx-folder-glyph" />
      {naming !== null ? (
        <Field
          autoFocus
          frameClassName="nx-folder-name-field"
          aria-label="The folder's name"
          data-testid="folder-rename"
          value={naming}
          maxLength={80}
          onFocus={(event) => event.currentTarget.select()}
          onChange={(event) => onNaming(event.target.value)}
          onBlur={onNamed}
          onClick={(event) => event.stopPropagation()}
          onKeyDown={(event) => {
            event.stopPropagation();
            if (event.key === "Enter") (event.target as HTMLInputElement).blur();
            if (event.key === "Escape") onNamingCancel();
          }}
        />
      ) : (
        <span className="nx-folder-name" data-testid="folder-name">{folder.name}</span>
      )}
      <span className="nx-folder-count" data-testid="folder-count">{folderCount(count)}</span>
      {dropping ? (
        <span className="nx-folder-say" data-testid="folder-drop-say">Drop to put it in {folder.name}</span>
      ) : (
        <span className="nx-row-tail nx-folder-tail">
          <span className="nx-row-when t-meta tnum text-ink-3">{when}</span>
          <span className="nx-row-actions flex items-center" data-always={menuOpen ? "" : undefined}>
            <IconButton
              label="More"
              title="Rename, start a project in it, or remove it"
              data-testid="folder-more"
              aria-haspopup="menu"
              aria-expanded={menuOpen}
              on={menuOpen}
              onClick={(event) => onMore(event.currentTarget)}
            >
              <MoreIcon size={16} />
            </IconButton>
          </span>
        </span>
      )}
    </div>
  );
}

/** The folder a project is in, said before its path where folders are
 *  not drawn: while finding, and in the archive and the trash. */
export function folderPrefix(folder: string | undefined, folders: ProjectFolder[]): string {
  if (!folder) return "";
  return folders.find((entry) => entry.id === folder)?.name ?? "";
}
