import type { TreeNode } from "./api";

/** The arithmetic of the Figure studio's screen, kept away from React so
 *  the cases can be listed: which files it offers, the names it shows for
 *  the server's palettes and lettering, the order the palettes come in,
 *  the sketch's points and ticks, and the size a figure prints at.
 *
 *  The colours and the widths themselves are never written here. They come
 *  from the server's options route, which reads them from
 *  `nexttex/figure_studio.py`, so the swatches, the sketch and the script
 *  cannot disagree.
 */

export type StudioPalette = { name: string; colours: string[] };

export type StudioOptions = {
  presets: Record<string, { column: number; page: number }>;
  aspect: Record<string, number>;
  palettes: StudioPalette[];
  fonts: string[];
  kinds: string[];
  widths: string[];
  formats: string[];
  dpis: number[];
};

export type StudioColumns = { columns: string[]; rows: string[][]; sample: string[][] };

export type StudioChoices = {
  kind: string;
  x: string;
  y: string[];
  preset: string;
  width: string;
  palette: string;
  font: string;
  formats: string[];
  dpi: number;
  name: string;
  xlabel: string;
  ylabel: string;
  panel: boolean;
};

/** What the screen calls each palette. A name the server adds later and
 *  this list does not know is shown with its first letter raised. */
export const PALETTE_LABELS: Record<string, string> = {
  ocean: "Ocean",
  gold: "Gold",
  pyla: "Your papers",
  pyla_marks: "Your papers, points",
  okabe_ito: "Colour-blind safe",
  vivid: "Vivid",
  olive: "Olive",
  rose: "Rose",
  sunset: "Sunset",
  lagoon: "Lagoon",
  forest: "Forest",
  berry: "Berry",
  nordic: "Nordic",
  mono: "Greyscale",
};

/** One line under a palette's name in the chooser, where it says more
 *  than the swatches do. */
export const PALETTE_NOTES: Record<string, string> = {
  pyla: "The ten colours of the curves in your pyridine paper",
  pyla_marks: "The blue, red and green of its points and crossings",
  okabe_ito: "Reads for every kind of colour blindness",
  vivid: "Saturated, for slides and posters",
  mono: "For a journal that prints in black and white",
};

const GROUPS: { heading: string; names: string[] }[] = [
  { heading: "Your colours", names: ["ocean", "gold"] },
  { heading: "From your papers", names: ["pyla", "pyla_marks"] },
];

export function paletteLabel(name: string): string {
  return PALETTE_LABELS[name] ?? name.charAt(0).toUpperCase() + name.slice(1).replace(/_/g, " ");
}

/** The palettes under the chooser's headings, in the server's order within
 *  each, with every palette the first two groups do not claim under More. */
export function paletteGroups(palettes: StudioPalette[]): { heading: string; palettes: StudioPalette[] }[] {
  const claimed = new Set(GROUPS.flatMap((group) => group.names));
  const out = GROUPS.map((group) => ({
    heading: group.heading,
    palettes: palettes.filter((palette) => group.names.includes(palette.name)),
  }));
  out.push({ heading: "More palettes", palettes: palettes.filter((palette) => !claimed.has(palette.name)) });
  return out.filter((group) => group.palettes.length);
}

/** Palettes whose name or note holds every word typed, in any case. */
export function filterPalettes(palettes: StudioPalette[], query: string): StudioPalette[] {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return palettes;
  return palettes.filter((palette) => {
    const hay = `${palette.name} ${paletteLabel(palette.name)} ${PALETTE_NOTES[palette.name] ?? ""}`.toLowerCase();
    return words.every((word) => hay.includes(word));
  });
}

export const FONT_LABELS: Record<string, string> = {
  paper: "Style sheet",
  pyla: "Your papers",
  sans: "Sans",
};

export const FONT_NOTES: Record<string, string> = {
  paper: "Times-like at 10 pt, as scripts/plotstyle.mplstyle sets it",
  pyla: "Times New Roman, bold axis labels at 12 pt, as in your papers",
  sans: "Helvetica or Arial, which some journals ask for",
};

/** The face the sketch draws its lettering in, so that the sketch reads
 *  like the figure the script will print. The figure is content, as the
 *  typeset page is, which is why a serif may appear here and nowhere else
 *  in the chrome. */
export const SKETCH_FACE: Record<string, { family: string; label: number; tick: number; labelWeight: number }> = {
  paper: { family: "'Times New Roman', Times, 'Nimbus Roman', serif", label: 10, tick: 9, labelWeight: 400 },
  pyla: { family: "'Times New Roman', Times, 'Nimbus Roman', serif", label: 12, tick: 11, labelWeight: 700 },
  sans: { family: "Helvetica, Arial, 'Liberation Sans', sans-serif", label: 10, tick: 9, labelWeight: 400 },
};

/** The sketch's paper and inks: the white the figure is saved on and the
 *  axis and text greys `scripts/plotstyle.mplstyle` sets, which are the
 *  figure's colours rather than the interface's, so they stay the same in
 *  either theme, as the typeset page does. */
export const SKETCH_INK = { paper: "#FFFFFF", axis: "#262626", text: "#141414" };

export const PRESET_LABELS: Record<string, string> = {
  article: "Plain article",
  acs: "ACS",
  rsc: "RSC",
  nature: "Nature",
  elsevier: "Elsevier",
  aps: "APS",
  ieee: "IEEE",
  aip: "AIP, as J. Chem. Phys.",
};

export const KIND_LABELS: Record<string, string> = { line: "Line", scatter: "Points", bar: "Bars" };

const DATA = /\.(csv|tsv|txt)$/i;

/** Every data file in the project the studio can read, by path. */
export function dataFiles(tree: TreeNode | null): string[] {
  const out: string[] = [];
  const walk = (node: TreeNode) => {
    if (node.type === "file") {
      if (DATA.test(node.name)) out.push(node.path);
      return;
    }
    for (const child of node.children ?? []) walk(child);
  };
  if (tree) walk(tree);
  return out.sort((a, b) => a.localeCompare(b));
}

/** A name the server's rule takes, made from the data file's: letters,
 *  digits, dashes and underscores, starting with a letter or digit, at
 *  most forty characters. */
export function nameFor(path: string): string {
  const stem = (path.split("/").pop() ?? "").replace(/\.[^.]+$/, "");
  const slug = stem.replace(/[^A-Za-z0-9_-]+/g, "-").replace(/^[-_]+|[-_]+$/g, "");
  return (slug || "figure-1").slice(0, 40);
}

export const NAME_RULE = /^[A-Za-z0-9][A-Za-z0-9_-]{0,39}$/;

export function number(text: string | undefined): number {
  if (text === undefined) return Number.NaN;
  const value = Number(text.trim());
  return text.trim() === "" ? Number.NaN : value;
}

/** Whether a column of the sample reads as numbers, most of it at least. */
export function isNumeric(sample: string[][], index: number): boolean {
  const cells = sample.map((row) => row[index]).filter((cell) => cell !== undefined && cell.trim() !== "");
  if (!cells.length) return false;
  return cells.filter((cell) => Number.isFinite(number(cell))).length / cells.length >= 0.8;
}

/** The choices a fresh file starts from: its first column across, the
 *  next numeric one or two up, and everything else the screen's own
 *  defaults. */
export function startingChoices(path: string, data: StudioColumns, kept: Partial<StudioChoices>): StudioChoices {
  const { columns, sample } = data;
  const x = columns[0] ?? "";
  const numericY = columns.slice(1).filter((_, k) => isNumeric(sample, k + 1));
  const y = (numericY.length ? numericY : columns.slice(1)).slice(0, 2);
  return {
    kind: kept.kind ?? (isNumeric(sample, 0) ? "line" : "bar"),
    x,
    y: y.length ? y : columns.slice(0, 1),
    preset: kept.preset ?? "aip",
    width: kept.width ?? "column",
    palette: kept.palette ?? "ocean",
    font: kept.font ?? "pyla",
    formats: kept.formats ?? ["pdf", "png"],
    dpi: kept.dpi ?? 600,
    name: nameFor(path),
    xlabel: "",
    ylabel: "",
    panel: false,
  };
}

/** The width and height a figure prints at, in inches, and its raster
 *  copy's size in pixels at the chosen resolution. */
export function printedSize(
  options: StudioOptions,
  preset: string,
  width: string,
  dpi: number,
  rows = 1,
): { inches: [number, number]; pixels: [number, number] } {
  const widths = options.presets[preset] ?? options.presets.article ?? { column: 3.4, page: 6.5 };
  const inches = width === "page" ? widths.page : widths.column;
  const aspect = options.aspect[width] ?? 0.5;
  const height = inches * aspect * rows;
  return {
    inches: [inches, height],
    pixels: [Math.round(inches * dpi), Math.round(height * dpi)],
  };
}

/** Round, readable tick values covering [lo, hi], about `count` of them. */
export function ticks(lo: number, hi: number, count = 5): number[] {
  if (!Number.isFinite(lo) || !Number.isFinite(hi)) return [];
  if (lo === hi) {
    const pad = Math.abs(lo) || 1;
    lo -= pad / 2;
    hi += pad / 2;
  }
  const raw = (hi - lo) / Math.max(count - 1, 1);
  const power = Math.pow(10, Math.floor(Math.log10(raw)));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * power).find((s) => s >= raw) ?? raw;
  const first = Math.floor(lo / step) * step;
  const out: number[] = [];
  for (let value = first; value <= hi + step * 1e-9; value += step) {
    out.push(Number(value.toFixed(10)));
    if (out.length > 20) break;
  }
  if (out[out.length - 1] < hi) out.push(Number((out[out.length - 1] + step).toFixed(10)));
  return out;
}

/** A tick's label: as few digits as it needs. */
export function tickLabel(value: number): string {
  if (value === 0) return "0";
  const abs = Math.abs(value);
  if (abs >= 1e5 || abs < 1e-3) return value.toExponential(1);
  return String(Number(value.toPrecision(6)));
}

/** The dash a sketch line takes, as the script's cycle draws it: solid
 *  for the palette's first pass, then dashed, dotted and dash-dotted, so
 *  every state of a long scan is a line of its own. In points. */
export function sketchDash(index: number, colours: number): string | undefined {
  const pass = Math.floor(index / Math.max(colours, 1)) % 4;
  return [undefined, "3.7 1.6", "1 1.65", "6.4 1.6 1 1.6"][pass];
}

export type SketchSeries = { name: string; points: [number, number][] };

/** The sample as numbers for the sketch: for a bar chart, the row's
 *  position across; otherwise the x column read as numbers, and rows
 *  whose x is not a number left out. */
export function sketchSeries(data: StudioColumns, choice: Pick<StudioChoices, "kind" | "x" | "y">): {
  series: SketchSeries[];
  categories: string[];
} {
  const xi = data.columns.indexOf(choice.x);
  const rows = data.sample;
  const categories = choice.kind === "bar" ? rows.map((row) => row[xi] ?? "") : [];
  const series = choice.y
    .map((column) => {
      const yi = data.columns.indexOf(column);
      const points: [number, number][] = [];
      rows.forEach((row, k) => {
        const x = choice.kind === "bar" ? k : number(row[xi]);
        const y = number(row[yi]);
        if (Number.isFinite(x) && Number.isFinite(y)) points.push([x, y]);
      });
      return { name: column, points };
    })
    .filter((one) => one.points.length);
  return { series, categories };
}
