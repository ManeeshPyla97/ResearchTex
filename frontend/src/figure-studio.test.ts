import { describe, expect, test } from "vitest";
import type { TreeNode } from "./api";
import {
  dataFiles,
  filterPalettes,
  isNumeric,
  nameFor,
  NAME_RULE,
  paletteGroups,
  paletteLabel,
  printedSize,
  sketchDash,
  sketchSeries,
  startingChoices,
  ticks,
  tickLabel,
  type StudioOptions,
} from "./figure-studio";

const OPTIONS: StudioOptions = {
  presets: { article: { column: 3.4, page: 6.5 }, aip: { column: 3.37, page: 6.69 } },
  aspect: { page: 0.45, column: 0.62 },
  palettes: [
    { name: "ocean", colours: ["#03396C"] },
    { name: "gold", colours: ["#B8860B"] },
    { name: "pyla", colours: ["#1F77B4"] },
    { name: "pyla_marks", colours: ["#0000FF"] },
    { name: "okabe_ito", colours: ["#0072B2"] },
    { name: "brand_new", colours: ["#123456"] },
  ],
  fonts: ["paper", "pyla", "sans"],
  kinds: ["line", "scatter", "bar"],
  widths: ["column", "page"],
  formats: ["pdf", "png", "svg", "tiff"],
  dpis: [150, 300, 600, 1200],
};

describe("the palettes", () => {
  test("ocean and gold lead, the writer's own come next, and the rest follow", () => {
    const groups = paletteGroups(OPTIONS.palettes);
    expect(groups.map((g) => g.heading)).toEqual(["Your colours", "From your papers", "More palettes"]);
    expect(groups[0].palettes.map((p) => p.name)).toEqual(["ocean", "gold"]);
    expect(groups[1].palettes.map((p) => p.name)).toEqual(["pyla", "pyla_marks"]);
    expect(groups[2].palettes.map((p) => p.name)).toEqual(["okabe_ito", "brand_new"]);
  });

  test("a palette the screen has no name for is still offered, by its own", () => {
    expect(paletteLabel("brand_new")).toBe("Brand new");
    expect(paletteLabel("pyla")).toBe("Your papers");
  });

  test("the chooser's field narrows by name and by note", () => {
    expect(filterPalettes(OPTIONS.palettes, "papers").map((p) => p.name)).toEqual(["pyla", "pyla_marks"]);
    expect(filterPalettes(OPTIONS.palettes, "colour blind").map((p) => p.name)).toEqual(["okabe_ito"]);
    expect(filterPalettes(OPTIONS.palettes, "  ")).toHaveLength(6);
  });
});

describe("the data", () => {
  test("every csv, tsv and txt file in the project is offered, sorted", () => {
    const tree: TreeNode = {
      name: "", path: "", type: "dir",
      children: [
        { name: "main.tex", path: "main.tex", type: "file" },
        { name: "data", path: "data", type: "dir", children: [
          { name: "widths.csv", path: "data/widths.csv", type: "file" },
          { name: "b.TSV", path: "data/b.TSV", type: "file" },
        ] },
        { name: "notes.txt", path: "notes.txt", type: "file" },
      ],
    } as TreeNode;
    expect(dataFiles(tree)).toEqual(["data/b.TSV", "data/widths.csv", "notes.txt"]);
    expect(dataFiles(null)).toEqual([]);
  });

  test("a figure is named after its data in a form the server takes", () => {
    expect(nameFor("data/uracil widths (v2).csv")).toBe("uracil-widths-v2");
    expect(nameFor("data/.csv")).toBe("figure-1");
    expect(NAME_RULE.test(nameFor("x/" + "a".repeat(80) + ".csv"))).toBe(true);
  });

  test("a fresh file starts with its first column across and numbers up", () => {
    const data = {
      columns: ["alpha", "label", "E1", "E2", "E3"],
      rows: [],
      sample: [["0.1", "a", "1", "2", "3"], ["0.2", "b", "2", "3", "4"]],
    };
    expect(isNumeric(data.sample, 1)).toBe(false);
    const choice = startingChoices("stab.csv", data, {});
    expect(choice.x).toBe("alpha");
    expect(choice.y).toEqual(["E1", "E2"]);
    expect(choice.kind).toBe("line");
    expect(choice.palette).toBe("ocean");
    expect(choice.font).toBe("pyla");
    expect(startingChoices("stab.csv", data, { palette: "gold" }).palette).toBe("gold");
  });

  test("bars stand at their row's place and a number that is not one is left out", () => {
    const data = { columns: ["k", "v"], rows: [], sample: [["a", "1"], ["b", "x"], ["c", "3"]] };
    const bars = sketchSeries(data, { kind: "bar", x: "k", y: ["v"] });
    expect(bars.categories).toEqual(["a", "b", "c"]);
    expect(bars.series[0].points).toEqual([[0, 1], [2, 3]]);
    const lines = sketchSeries(data, { kind: "line", x: "k", y: ["v"] });
    expect(lines.series).toEqual([]);
  });
});

describe("the sizes and the ticks", () => {
  test("a column figure for AIP prints at 3.37 inches and its raster follows the dpi", () => {
    const size = printedSize(OPTIONS, "aip", "column", 600);
    expect(size.inches[0]).toBe(3.37);
    expect(size.inches[1]).toBeCloseTo(3.37 * 0.62);
    expect(size.pixels).toEqual([2022, Math.round(3.37 * 0.62 * 600)]);
  });

  test("ticks are round and cover the range", () => {
    expect(ticks(0, 10)).toEqual([0, 2.5, 5, 7.5, 10]);
    const t = ticks(0.013, 0.161);
    expect(t[0]).toBeLessThanOrEqual(0.013);
    expect(t[t.length - 1]).toBeGreaterThanOrEqual(0.161);
    expect(ticks(3, 3).length).toBeGreaterThan(1);
    expect(tickLabel(0.30000000000000004)).toBe("0.3");
    expect(tickLabel(250000)).toBe("2.5e+5");
  });
});

describe("many states", () => {
  test("past the palette's colours the lines are dashed, as the script draws them", () => {
    expect(sketchDash(0, 6)).toBeUndefined();
    expect(sketchDash(5, 6)).toBeUndefined();
    expect(sketchDash(6, 6)).toBe("3.7 1.6");
    expect(sketchDash(12, 6)).toBe("1 1.65");
    expect(sketchDash(24, 6)).toBeUndefined();
  });
});
