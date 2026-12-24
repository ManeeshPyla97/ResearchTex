import { test, expect, type Page } from "../fixtures";
import { seedProject } from "../server";

// A ResearchTex of its own: this spec counts the projects screen's rows and
// keeps folders and open ones, which a shared server would mix with others.
test.use({ ownServer: true });

/** Folders on the projects screen, in the list.
 *
 *  A folder is ResearchTex's own grouping, drawn as a line on the ground with
 *  its projects indented under it. A project goes in from its menu, Move
 *  to a folder, or by dragging it onto the line; nothing on disk moves.
 *  The direction page's section "Folders and tiles on the projects
 *  screen" is the drawing this follows.
 */

async function land(app: { base: string; token: string }, page: Page) {
  await page.goto(`${app.base}/?token=${app.token}`);
  await page.getByRole("heading", { name: "Projects" }).waitFor();
}

async function post(app: { base: string; token: string }, path: string, body: object) {
  const response = await fetch(`${app.base}/api${path}`, {
    method: "POST",
    headers: { "content-type": "application/json", "x-nexttex-token": app.token },
    body: JSON.stringify(body),
  });
  return response.json();
}

const rowNamed = (page: Page, name: string) => page.getByTestId("project-row").filter({ hasText: name });
const line = (page: Page, name: string) => page.getByTestId("folder-line").filter({ hasText: name });

test("New folder from a row's menu makes the folder around it, named in place", async ({ app, page }) => {
  await seedProject(app, "thesis");
  await seedProject(app, "conical");
  await land(app, page);
  await rowNamed(page, "conical").hover();
  await rowNamed(page, "conical").getByTestId("row-more").click();
  await page.getByTestId("row-move").click();
  // The same menu, now the list of places: no folders yet, so Not in a
  // folder is chosen and New folder is last.
  const menu = page.getByTestId("move-menu");
  await expect(menu).toContainText("Move conical to");
  await expect(menu.getByTestId("move-out")).toHaveAttribute("aria-checked", "true");
  await menu.getByTestId("move-new-folder").click();
  const field = page.getByTestId("folder-rename");
  await expect(field).toBeFocused();
  await expect(field).toHaveValue("New folder");
  await field.fill("Papers");
  await field.press("Enter");
  await expect(line(page, "Papers")).toBeVisible();
  await expect(line(page, "Papers").getByTestId("folder-count")).toHaveText("1 project");
  // Open, with the project indented under it.
  await expect(line(page, "Papers")).toHaveAttribute("aria-expanded", "true");
  await expect(page.getByTestId("folder").getByTestId("project-row")).toHaveText(/conical/);

  // Escape on a fresh folder takes it away and puts the project back.
  await rowNamed(page, "thesis").hover();
  await rowNamed(page, "thesis").getByTestId("row-more").click();
  await page.getByTestId("row-move").click();
  await page.getByTestId("move-new-folder").click();
  await page.getByTestId("folder-rename").press("Escape");
  await expect(page.getByTestId("folder-line")).toHaveCount(1);
  await expect(page.getByTestId("project-row")).toHaveCount(2);
});

test("a folder opens and closes by press and by the arrows, and stays as it was left", async ({ app, page }) => {
  const one = await seedProject(app, "conical");
  const two = await seedProject(app, "methanol");
  await seedProject(app, "resume");
  const papers = await post(app, "/folders", { name: "Papers", project: one.id });
  await post(app, `/projects/${two.id}/folder`, { folder: papers.id });
  await land(app, page);
  const papersLine = line(page, "Papers");
  await expect(papersLine.getByTestId("folder-count")).toHaveText("2 projects");
  // Closed at first: its projects are not drawn.
  await expect(papersLine).toHaveAttribute("aria-expanded", "false");
  await expect(page.getByTestId("project-row")).toHaveCount(1);
  await papersLine.click();
  await expect(page.getByTestId("project-row")).toHaveCount(3);
  await papersLine.focus();
  await papersLine.press("ArrowLeft");
  await expect(papersLine).toHaveAttribute("aria-expanded", "false");
  await papersLine.press("ArrowRight");
  await expect(papersLine).toHaveAttribute("aria-expanded", "true");
  // Right again steps into it, onto its first row, the newest, and Left
  // from a row inside goes back.
  await papersLine.press("ArrowRight");
  const first = page.getByTestId("folder").getByTestId("project-row").first();
  await expect(first).toHaveText(/methanol/);
  await expect(first).toBeFocused();
  await first.press("ArrowLeft");
  await expect(papersLine).toBeFocused();
  // Kept per browser.
  await page.reload();
  await page.getByRole("heading", { name: "Projects" }).waitFor();
  await expect(line(page, "Papers")).toHaveAttribute("aria-expanded", "true");
});

test("a dragged row goes into a folder, and out onto the list's ground", async ({ app, page }) => {
  const one = await seedProject(app, "conical");
  await seedProject(app, "resume");
  await post(app, "/folders", { name: "Grants", project: one.id });
  await land(app, page);
  const grants = line(page, "Grants");
  const resume = rowNamed(page, "resume");
  const from = await resume.boundingBox();
  const to = await grants.boundingBox();
  await page.mouse.move(from!.x + 40, from!.y + 20);
  await page.mouse.down();
  await page.mouse.move(to!.x + 200, to!.y + 20, { steps: 8 });
  // The drop target: the hint's wash and edge, and what a drop does.
  await expect(grants).toHaveAttribute("data-drop", "");
  await expect(grants.getByTestId("folder-drop-say")).toHaveText("Drop to put it in Grants");
  await page.mouse.up();
  await expect(grants.getByTestId("folder-count")).toHaveText("2 projects");
  await expect(grants).not.toHaveAttribute("data-drop", "");

  // Open it and drag one out, onto the ground under the list.
  await grants.click();
  const inside = rowNamed(page, "resume");
  const start = await inside.boundingBox();
  const list = await page.getByTestId("project-list").boundingBox();
  await page.mouse.move(start!.x + 40, start!.y + 20);
  await page.mouse.down();
  await page.mouse.move(list!.x + 300, list!.y + list!.height - 20, { steps: 8 });
  await page.mouse.up();
  await expect(grants.getByTestId("folder-count")).toHaveText("1 project");
});

test("Move to a folder, finding, the archive and removing a folder", async ({ app, page }) => {
  const one = await seedProject(app, "conical");
  const two = await seedProject(app, "methanol");
  await seedProject(app, "thesis");
  const papers = await post(app, "/folders", { name: "Papers", project: one.id });
  await post(app, "/folders", { name: "Grants" });
  await post(app, `/projects/${two.id}/folder`, { folder: papers.id });
  await land(app, page);
  await line(page, "Papers").click();

  // The menu's list: each folder a radio, the current one chosen.
  await rowNamed(page, "methanol").hover();
  await rowNamed(page, "methanol").getByTestId("row-more").click();
  await page.getByTestId("row-move").click();
  const menu = page.getByTestId("move-menu");
  await expect(menu.getByRole("menuitemradio")).toHaveText(["Grants", "Papers", "Not in a folder"]);
  await expect(menu.getByRole("menuitemradio", { name: "Papers" })).toHaveAttribute("aria-checked", "true");
  await menu.getByRole("menuitemradio", { name: "Grants" }).click();
  await expect(line(page, "Grants").getByTestId("folder-count")).toHaveText("1 project");
  await expect(line(page, "Papers").getByTestId("folder-count")).toHaveText("1 project");

  // Finding flattens the list and names the folder before the path.
  await page.getByTestId("project-filter").fill("o");
  await expect(page.getByTestId("folder-line")).toHaveCount(0);
  await expect(rowNamed(page, "conical").getByTestId("row-folder")).toHaveText("Papers · ");
  await expect(rowNamed(page, "thesis").getByTestId("row-folder")).toHaveCount(0);
  await page.getByTestId("project-filter").fill("");

  // Archived keeps the folder: named there, and Restore puts it back.
  await rowNamed(page, "conical").hover();
  await rowNamed(page, "conical").getByTestId("row-more").click();
  await page.getByTestId("row-archive").click();
  await page.getByTestId("view-archived").click();
  await expect(page.getByTestId("folder-line")).toHaveCount(0);
  await expect(rowNamed(page, "conical").getByTestId("row-folder")).toHaveText("Papers · ");
  await rowNamed(page, "conical").hover();
  await rowNamed(page, "conical").getByTestId("row-restore").click();
  await page.getByTestId("view-active").click();
  await expect(line(page, "Papers").getByTestId("folder-count")).toHaveText("1 project");

  // A folder's menu: Rename, New project in this folder, and last Remove
  // the folder, which keeps its projects.
  await line(page, "Papers").hover();
  await line(page, "Papers").getByTestId("folder-more").click();
  const folderMenu = page.getByTestId("folder-menu");
  await expect(folderMenu.getByRole("menuitem")).toHaveText(["Rename", "New project in this folder", "Remove the folder"]);
  await expect(folderMenu.getByRole("menuitem", { name: "Remove the folder" })).not.toHaveAttribute("data-danger", "true");
  await folderMenu.getByRole("menuitem", { name: "Rename" }).click();
  await page.getByTestId("folder-rename").fill("grants");
  await page.getByTestId("folder-rename").press("Enter");
  await expect(page.getByTestId("list-error")).toHaveText("A folder called grants is already there.");
  await line(page, "Papers").hover();
  await line(page, "Papers").getByTestId("folder-more").click();
  await page.getByTestId("folder-remove").click();
  await expect(line(page, "Papers")).toHaveCount(0);
  await expect(rowNamed(page, "conical")).toBeVisible();
  await expect(page.getByTestId("view-active")).toHaveText(/^Projects\s*3$/);
});
