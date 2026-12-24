import { mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";

import { test, expect, type Page } from "../fixtures";
import { seedProject } from "../server";

// A ResearchTex of its own: it keeps the screen's view and counts its tiles.
test.use({ ownServer: true });

/** The tile view of the projects screen.
 *
 *  Two glyphs at the end of the line choose List or Tiles, kept per
 *  browser. A tile is the row's card with the top of the project's first
 *  page above its name; a folder's tile stacks its projects' pages and
 *  opens into its own view, the title saying "Projects › Papers". The
 *  direction page's section "Folders and tiles on the projects screen"
 *  is the drawing this follows.
 */

/** A one-page PDF with real offsets, as `tests/test_first_page.py` makes. */
function tinyPdf(text: string): Buffer {
  const stream = `BT /F1 24 Tf 72 720 Td (${text}) Tj ET`;
  const objects = [
    "<< /Type /Catalog /Pages 2 0 R >>",
    "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
    "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
    `<< /Length ${stream.length} >>\nstream\n${stream}\nendstream`,
    "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
  ];
  let out = "%PDF-1.4\n";
  const offsets: number[] = [];
  objects.forEach((body, index) => {
    offsets.push(out.length);
    out += `${index + 1} 0 obj\n${body}\nendobj\n`;
  });
  const xref = out.length;
  out += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n`;
  out += offsets.map((o) => `${String(o).padStart(10, "0")} 00000 n \n`).join("");
  out += `trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`;
  return Buffer.from(out, "latin1");
}

async function post(app: { base: string; token: string }, path: string, body: object) {
  const response = await fetch(`${app.base}/api${path}`, {
    method: "POST",
    headers: { "content-type": "application/json", "x-nexttex-token": app.token },
    body: JSON.stringify(body),
  });
  return response.json();
}

async function land(app: { base: string; token: string }, page: Page) {
  await page.goto(`${app.base}/?token=${app.token}`);
  await page.getByRole("heading", { name: "Projects" }).waitFor();
}

const tileNamed = (page: Page, name: string) => page.getByTestId("project-tile").filter({ hasText: name });
const folderTile = (page: Page, name: string) => page.getByTestId("folder-tile").filter({ hasText: name });

test("the switch chooses tiles and keeps them; a tile shows its first page or says why not", async ({ app, page }) => {
  const thesis = await seedProject(app, "thesis");
  mkdirSync(join(thesis.root, "build"), { recursive: true });
  writeFileSync(join(thesis.root, "build", "main.pdf"), tinyPdf("Thesis"));
  await seedProject(app, "resume");
  await land(app, page);
  const layout = page.getByTestId("project-layout");
  await expect(page.getByTestId("layout-list")).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByTestId("layout-tiles")).toHaveAttribute("title", "Tiles");
  await page.getByTestId("layout-tiles").click();
  await expect(page.getByTestId("project-tiles")).toBeVisible();
  await expect(page.getByTestId("project-row")).toHaveCount(0);
  await expect(page.getByTestId("project-tile")).toHaveCount(2);
  await expect(layout).toBeVisible();

  // The built project's page, or, on a machine without pdftocairo, the
  // tile says that is why; the project never built says so.
  const built = tileNamed(page, "thesis");
  await expect(async () => {
    // Counted first: a locator's own read waits for its element, and only
    // one of the two is ever there.
    const img = built.getByTestId("tile-page");
    const none = built.getByTestId("tile-no-page");
    const drawn = (await img.count()) ? await img.evaluate((el: HTMLImageElement) => el.naturalWidth) : 0;
    const said = (await none.count()) ? await none.textContent() : "";
    expect(drawn > 0 || said === "No picture of the page").toBe(true);
  }).toPass({ timeout: 10_000 });
  await expect(tileNamed(page, "resume").getByTestId("tile-no-page")).toHaveText("Not built yet");

  // No path on a tile; under the pointer, Share and More beside the date.
  await expect(built).not.toContainText(thesis.root);
  await built.hover();
  await expect(built.getByTestId("row-share")).toBeVisible();
  await expect(built.getByTestId("row-opened")).toBeVisible();

  // Kept per browser.
  await page.reload();
  await page.getByRole("heading", { name: "Projects" }).waitFor();
  await expect(page.getByTestId("layout-tiles")).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByTestId("project-tile")).toHaveCount(2);
  // The arrows walk the grid; Enter opens.
  await page.getByTestId("project-tile").first().focus();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByTestId("project-tile").nth(1)).toBeFocused();
  await page.keyboard.press("ArrowLeft");
  await expect(page.getByTestId("project-tile").first()).toBeFocused();
});

test("a folder's tile opens into its own view, and Projects in the title, or Backspace, goes back", async ({ app, page }) => {
  const one = await seedProject(app, "conical");
  const two = await seedProject(app, "methanol");
  await seedProject(app, "thesis");
  const papers = await post(app, "/folders", { name: "Papers", project: one.id });
  await post(app, `/projects/${two.id}/folder`, { folder: papers.id });
  await land(app, page);
  await page.getByTestId("layout-tiles").click();
  const tile = folderTile(page, "Papers");
  await expect(tile.getByTestId("folder-count")).toHaveText("2 projects");
  await expect(page.getByTestId("project-tile")).toHaveCount(1);
  await tile.click();
  await expect(page.getByTestId("crumb-folder")).toHaveText("Papers");
  await expect(page.getByTestId("project-tile")).toHaveCount(2);
  await expect(page.getByTestId("folder-tile")).toHaveCount(0);
  await page.getByTestId("crumb-projects").click();
  await expect(page.getByTestId("crumb-folder")).toHaveCount(0);
  await expect(page.getByTestId("folder-tile")).toHaveCount(1);
  await folderTile(page, "Papers").focus();
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("crumb-folder")).toHaveText("Papers");
  await page.locator("body").press("Backspace");
  await expect(page.getByTestId("folder-tile")).toHaveCount(1);
});

test("a tile dragged onto a folder goes in, and onto Projects in the title comes out", async ({ app, page }) => {
  const one = await seedProject(app, "conical");
  await seedProject(app, "resume");
  await post(app, "/folders", { name: "Grants", project: one.id });
  await land(app, page);
  await page.getByTestId("layout-tiles").click();
  const grants = folderTile(page, "Grants");
  const from = await tileNamed(page, "resume").boundingBox();
  const to = await grants.boundingBox();
  await page.mouse.move(from!.x + 60, from!.y + 60);
  await page.mouse.down();
  await page.mouse.move(to!.x + 60, to!.y + 60, { steps: 8 });
  await expect(grants).toHaveAttribute("data-drop", "");
  await expect(grants.getByTestId("folder-drop-say")).toHaveText("Drop to put it in Grants");
  await page.mouse.up();
  await expect(grants.getByTestId("folder-count")).toHaveText("2 projects");

  await grants.click();
  await expect(page.getByTestId("project-tile")).toHaveCount(2);
  const inside = await tileNamed(page, "resume").boundingBox();
  const crumb = page.getByTestId("crumb-projects");
  const up = await crumb.boundingBox();
  await page.mouse.move(inside!.x + 60, inside!.y + 60);
  await page.mouse.down();
  await page.mouse.move(up!.x + 20, up!.y + 12, { steps: 8 });
  await expect(crumb).toHaveAttribute("data-drop", "");
  await page.mouse.up();
  await expect(page.getByTestId("project-tile")).toHaveCount(1);
  await crumb.click();
  await expect(page.getByTestId("project-tile").filter({ hasText: "resume" })).toHaveCount(1);
});

test("the archive in tiles is flat, and a narrow window still fits the grid", async ({ app, page }) => {
  const one = await seedProject(app, "conical");
  await seedProject(app, "thesis");
  await post(app, "/folders", { name: "Papers", project: one.id });
  await post(app, `/projects/${one.id}/state`, { state: "archived" });
  await land(app, page);
  await page.getByTestId("layout-tiles").click();
  await page.getByTestId("view-archived").click();
  await expect(page.getByTestId("folder-tile")).toHaveCount(0);
  await expect(page.getByTestId("project-tile")).toHaveCount(1);
  await expect(tileNamed(page, "conical").getByTestId("row-opened")).toContainText("Papers · archived");
  await page.getByTestId("view-active").click();
  await page.setViewportSize({ width: 520, height: 800 });
  const grid = page.getByTestId("project-tiles");
  const box = await grid.boundingBox();
  const width = await page.evaluate(() => document.documentElement.clientWidth);
  expect(box!.x + box!.width).toBeLessThanOrEqual(width);
});
