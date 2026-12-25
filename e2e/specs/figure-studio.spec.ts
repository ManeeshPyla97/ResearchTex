import { spawnSync } from "node:child_process";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { test, expect } from "../fixtures";

/** The Figure studio.
 *
 *  A data file's menu opens it on that file; the form's choices redraw the
 *  sketch beside it at once; the palettes are offered in a chooser with
 *  Ocean and Gold first and the writer's own after them; and Make figure
 *  saves a script into scripts/ and runs it, so the real figure is in the
 *  script's pane and its files in figures/.
 */

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..", "..");

const CSV = "alpha,E1,E2,E3\n" +
  Array.from({ length: 40 }, (_, k) => {
    const a = 0.05 * (k + 1);
    return `${a.toFixed(2)},${(1 + a).toFixed(3)},${(2 + 2 * a).toFixed(3)},${(3 + a * a).toFixed(3)}`;
  }).join("\n") + "\n";

async function putData({ app, project }: any) {
  const answer = await fetch(`${app.base}/api/projects/${project.id}/file`, {
    method: "PUT",
    headers: { "content-type": "application/json", "x-nexttex-token": app.token },
    body: JSON.stringify({ path: "stabilization.csv", text: CSV, compile: false, create: true }),
  });
  expect(answer.ok).toBe(true);
}

test("a data file's menu opens the studio, and the choices redraw the sketch", async ({ app, project, tab }) => {
  await expect(tab.locator(".cm-editor")).toBeVisible({ timeout: 45_000 });
  await putData({ app, project });
  const row = tab.getByRole("treeitem", { name: /stabilization\.csv/ }).first();
  await expect(row).toBeVisible({ timeout: 15_000 });
  await row.getByLabel("Actions for stabilization.csv").click();
  await tab.getByRole("button", { name: "Make a figure…" }).click();

  const sheet = tab.getByTestId("figure-studio");
  await expect(sheet).toBeVisible();
  await expect(sheet.getByTestId("studio-data")).toHaveValue("stabilization.csv");
  await expect(sheet.getByTestId("studio-x")).toHaveValue("alpha");
  // The first two numeric columns up, each in the palette's colour.
  await expect(sheet.getByTestId("studio-y-column").filter({ hasText: "E1" })).toHaveAttribute("aria-pressed", "true");
  await expect(sheet.getByTestId("studio-y-column").filter({ hasText: "E2" })).toHaveAttribute("aria-pressed", "true");
  const sketch = sheet.getByTestId("studio-sketch");
  await expect(sketch.locator("polyline")).toHaveCount(2);
  const first = await sketch.locator("polyline").first().getAttribute("stroke");
  expect(first?.toLowerCase()).toBe("#03396c");

  // A third column draws a third line.
  await sheet.getByTestId("studio-y-column").filter({ hasText: "E3" }).click();
  await expect(sketch.locator("polyline")).toHaveCount(3);

  // The chooser: Ocean and Gold first, then the writer's own.
  await sheet.getByTestId("studio-palette-change").click();
  const rows = sheet.getByTestId("studio-palette-row");
  await expect(rows.nth(0)).toHaveAttribute("data-palette", "ocean");
  await expect(rows.nth(1)).toHaveAttribute("data-palette", "gold");
  await expect(rows.nth(2)).toHaveAttribute("data-palette", "pyla");
  expect(await rows.count()).toBeGreaterThanOrEqual(12);
  // Escape goes back to the form rather than closing the sheet.
  await tab.keyboard.press("Escape");
  await expect(sheet.getByTestId("studio-form")).toBeVisible();
  await sheet.getByTestId("studio-palette-change").click();
  await sheet.locator('[data-palette="pyla"]').click();
  await expect(sheet.getByTestId("studio-palette")).toContainText("Your papers");
  expect((await sketch.locator("polyline").first().getAttribute("stroke"))?.toLowerCase()).toBe("#1f77b4");

  // A page-wide AIP figure reads its width off the journal.
  await sheet.getByTestId("studio-preset").selectOption("aip");
  await sheet.getByTestId("studio-width-page").click();
  await expect(sheet.getByTestId("studio-size")).toContainText("6.69 by");

  // The choices are remembered for the next figure.
  await sheet.getByRole("button", { name: "Cancel" }).click();
  await expect(sheet).toHaveCount(0);
  await tab.getByTestId("bar-sections").click();
  await tab.getByTestId("structure-figures").click();
  await tab.getByTestId("figures-studio").click();
  await expect(tab.getByTestId("studio-palette")).toContainText("Your papers");
});

test("Make figure saves the script, runs it, and the figure is drawn", async ({ app, project, tab }) => {
  const probe = spawnSync(
    join(ROOT, ".venv", "bin", "python"), ["-c", "import matplotlib"], { stdio: "ignore" },
  );
  test.skip(probe.status !== 0, "matplotlib is not installed in the server's interpreter");
  await expect(tab.locator(".cm-editor")).toBeVisible({ timeout: 45_000 });
  await putData({ app, project });
  const row = tab.getByRole("treeitem", { name: /stabilization\.csv/ }).first();
  await expect(row).toBeVisible({ timeout: 15_000 });
  await row.getByLabel("Actions for stabilization.csv").click();
  await tab.getByRole("button", { name: "Make a figure…" }).click();
  const sheet = tab.getByTestId("figure-studio");
  await sheet.getByTestId("studio-name").fill("stab");
  await sheet.getByTestId("studio-make").click();
  await expect(sheet).toHaveCount(0);
  await expect(tab.getByTestId("script-pane")).toBeVisible();
  await expect(tab.getByTestId("script-saved")).toContainText("figures/stab.pdf", { timeout: 60_000 });
  await expect(tab.locator(".cm-content")).toContainText("Figure studio");
});
