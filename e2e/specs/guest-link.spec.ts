import { test, expect } from "../fixtures";
import { landed } from "../typing";

// A ResearchTex of its own: host mode and guest links are the whole
// install's, and a shared server holds every other test's projects.
test.use({ ownServer: true });

/** A browser guest, end to end: the owner makes a link in the People
 *  drawer, somebody with no install opens it in a browser of their own,
 *  gives a name, and edits the one project, and what they type is in the
 *  owner's History under that name. Revoking puts them out.
 *
 *  What the server refuses a guest is held route by route in
 *  tests/api/test_guest_routes.py; this holds what the guest sees. */
test("a guest opens a link, gives a name and edits the one project", async ({
  app, project, tab, browser,
}) => {
  const post = (path: string, data: unknown) => tab.request.post(`${app.base}${path}`, { data });
  expect((await post("/api/host", { on: true })).ok()).toBeTruthy();
  expect((await post("/api/host/guests", { enabled: true })).ok()).toBeTruthy();

  await tab.getByTestId("bar-people").click();
  await tab.getByTestId("guest-link-make").click();
  const field = tab.getByTestId("guest-link-text");
  await expect(field).toHaveValue(/\/guest\//);
  const url = await field.inputValue();
  // Made at 127.0.0.1, so the drawer says it opens only here, and the
  // email draft waits for an address.
  await expect(tab.getByTestId("guest-link-only-here")).toBeVisible();
  await expect(tab.getByTestId("guest-link-email-open")).toBeDisabled();
  await tab.getByTestId("guest-link-email-to").fill("dana@uni.example");
  await expect(tab.getByTestId("guest-link-email-open")).toBeEnabled();

  const context = await browser.newContext();
  try {
    const guest = await context.newPage();
    await guest.goto(url);
    await guest.getByLabel("Your name").fill("Dana");
    await guest.getByRole("button", { name: "Open the paper" }).click();

    // Straight into the project, with only the drawers a guest can use
    // and no Settings, no agent and no list of projects.
    await expect(guest.getByTestId("guest-name")).toHaveText("Editing as Dana", { timeout: 20_000 });
    await expect(guest.getByTestId("editor-host")).toHaveAttribute("data-shown", /./, { timeout: 20_000 });
    await expect(guest.getByTestId("bar-history")).toBeVisible();
    await expect(guest.getByTestId("bar-comments")).toBeVisible();
    for (const refused of ["git", "people", "trash", "download", "papers", "submit"]) {
      await expect(guest.getByTestId(`bar-${refused}`)).toHaveCount(0);
    }
    await expect(guest.getByTestId("appearance")).toHaveCount(0);
    await expect(guest.getByTestId("report-problem")).toHaveCount(0);

    await guest.locator(".cm-content").click();
    await guest.keyboard.press("Control+Home");
    await guest.keyboard.type("% a correction from Dana\n");
    await landed(app, project, "% a correction from Dana");

    // Hers in the owner's History, by the name she gave.
    await tab.getByTestId("bar-history").click();
    await expect(tab.getByTestId("version-who").first()).toHaveText("Dana", { timeout: 15_000 });

    // And the owner sees who came in by the link, and can end it.
    await tab.getByTestId("bar-people").click();
    await expect(tab.getByTestId("guest-link-row")).toContainText("Dana");
    await tab.getByTestId("guest-link-revoke").click();
    await expect(tab.getByTestId("guest-link-row")).toHaveCount(0);
    const after = await guest.request.get(`${app.base}/api/projects/${project.id}/tree`);
    expect(after.status()).toBe(401);
  } finally {
    await context.close();
    await post("/api/host/guests", { enabled: false });
    await post("/api/host", { on: false });
  }
});
