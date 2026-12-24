import { test, expect } from "../fixtures";
import type { Locator, Page } from "@playwright/test";
import * as fs from "node:fs";
import * as path from "node:path";
import { png as pngOf } from "../png";

/** The fidelity pass: one surface at a time, beside the direction page.
 *
 *  Not a check. The visual overhaul was planned on a direction page the
 *  writer agreed to surface by surface, and the rule of that run is that
 *  every surface is rendered from the running app and put beside the
 *  page's drawing of it before its commit. This spec renders the named
 *  surfaces, in both themes, and writes each one's element screenshot
 *  where a person can open it beside the page:
 *
 *    NEXTTEX_FIDELITY=tab-menu,palette \
 *      npx playwright test -c shots.config.ts shots/fidelity.spec.ts
 *
 *  With no list it renders every surface it knows. Each surface is an
 *  entry in SURFACES below: how to open it, and the element to photograph.
 *  A surface that needs a state the fixture cannot make (a collaborator,
 *  a waiting update) says so and is compared by hand.
 */

const OUT = process.env.NEXTTEX_FIDELITY_DIR ?? path.join(process.cwd(), "shots", "fidelity");
const WANTED = (process.env.NEXTTEX_FIDELITY ?? "").split(",").map((s) => s.trim()).filter(Boolean);
const THEMES = ["dark", "light"] as const;

type Surface = {
  /** Opens the surface and returns what to photograph. */
  open: (tab: Page) => Promise<Locator>;
  /** Puts the app back so the next surface starts clean. */
  close?: (tab: Page) => Promise<void>;
};

/** Show a drawer from the bar; a press on the one showing would fold it. */
async function showDrawer(tab: Page, id: string) {
  const drawer = tab.getByTestId("drawer");
  const showing = (await drawer.count()) > 0 && (await drawer.getAttribute("data-drawer")) === id;
  if (!showing) await tab.getByTestId(`bar-${id}`).click();
}

/** The running instance and its project, for a surface that has to
 *  reach the server itself. */
let ctx: { base: string; token: string; id: string; root: string } | null = null;
let scanned = false;

/** A second project beside the harness's, registered and put in a state
 *  through the route, so a view has a row to draw. */
async function seedState(tab: Page, state: "archived" | "trashed", name: string) {
  const root = `${ctx!.root}-${name}`;
  if (!fs.existsSync(root)) fs.cpSync(ctx!.root, root, { recursive: true });
  const added = await tab.request.post(`${ctx!.base}/api/projects`, { data: { path: root } });
  const { id } = await added.json();
  await tab.request.post(`${ctx!.base}/api/projects/${id}/state`, { data: { state } });
}

/** The sentence the comment surfaces are drawn on, at the end of the
 *  file, with its last word selected. */
async function commentSentence(tab: Page) {
  await tab.locator(".cm-content").click();
  await tab.keyboard.press("Control+End");
  await tab.keyboard.press("Enter");
  await tab.keyboard.type("The fast component is 180 fs in hexane.");
  await tab.keyboard.press("ArrowLeft");
  for (let i = 0; i < 6; i += 1) await tab.keyboard.press("Shift+ArrowLeft");
}

/** A thread on the sentence, posted, for a surface that shows one. */
async function aComment(tab: Page) {
  await commentSentence(tab);
  await tab.getByTestId("selection-comment").click();
  await tab.getByRole("textbox", { name: "Comment" }).fill("Which solvent is the slow one?");
  await tab.keyboard.press("Control+Enter");
  await tab.locator(".cm-content .nx-comment").last().waitFor();
}

const escape = async (tab: Page) => {
  await tab.keyboard.press("Escape");
  await tab.waitForTimeout(150);
};

/** A project with a name longer than a narrow drawer, registered beside
 *  the harness's from a copy of it, and opened through the switcher. */
const LONG_NAME = "NX-TeraChem Interface with Uracil";
async function openLongNamed(tab: Page) {
  const root = path.join(path.dirname(ctx!.root), LONG_NAME);
  if (!fs.existsSync(root)) {
    fs.cpSync(ctx!.root, root, { recursive: true });
    await tab.request.post(`${ctx!.base}/api/projects`, { data: { path: root } });
  }
  await tab.getByTestId("switch-project").click();
  await tab.getByText("Projects", { exact: true }).waitFor();
  await tab.getByTestId("project-row").filter({ hasText: LONG_NAME }).first().click();
  await tab.locator(".cm-editor").waitFor({ timeout: 30_000 });
  await tab.waitForTimeout(400);
}

/** Back to the harness's own project, whose row is named after its root. */
async function backToHarness(tab: Page) {
  await tab.mouse.move(800, 600);
  await tab.getByTestId("switch-project").click();
  await tab.getByText("Projects", { exact: true }).waitFor();
  await tab.getByTestId("project-row").filter({ hasText: path.basename(ctx!.root) }).first().click();
  await tab.locator(".cm-editor").waitFor({ timeout: 30_000 });
  await tab.waitForTimeout(400);
}

/** Drag the drawer's handle by `dx`; the layout clamps the width. */
async function dragRail(tab: Page, dx: number) {
  const handle = tab.locator(".nx-handle").first();
  const h = (await handle.boundingBox())!;
  await tab.mouse.move(h.x, h.y + 300);
  await tab.mouse.down();
  await tab.mouse.move(h.x + dx, h.y + 300, { steps: 8 });
  await tab.waitForTimeout(120);
  await tab.mouse.up();
  await tab.mouse.move(800, 600);
  await tab.waitForTimeout(200);
}

/** Hover the character after `needle` on the line holding `lineText`, the
 *  way writing.spec.ts does: measured and moved again until the card is
 *  there, because CodeMirror refuses a hover whose pointer no longer
 *  resolves to the position it measured. */
async function hoverAt(tab: Page, lineText: string, needle: string, card: string, type = true): Promise<Locator> {
  const editor = tab.locator(".cm-content");
  await editor.click();
  await tab.keyboard.press("Control+End");
  if (type) {
    await tab.keyboard.type(`\n${lineText}`);
    await tab.waitForTimeout(300);
  }
  const measure = () => tab.evaluate(({ lineText, needle }) => {
    const line = [...document.querySelectorAll(".cm-line")].find((el) => el.textContent?.includes(lineText.slice(0, 12)));
    if (!line) return null;
    const target = line.textContent!.indexOf(needle) + 1;
    const walker = document.createTreeWalker(line, NodeFilter.SHOW_TEXT);
    let seen = 0;
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      const length = node.textContent!.length;
      if (seen + length > target) {
        const range = document.createRange();
        range.setStart(node, target - seen);
        range.setEnd(node, target - seen + 1);
        const box = range.getBoundingClientRect();
        return { x: box.x + box.width / 2, y: box.y + box.height / 2 };
      }
      seen += length;
    }
    return null;
  }, { lineText, needle });
  for (let tries = 0; tries < 20; tries += 1) {
    const point = await measure();
    if (point) {
      await tab.mouse.move(point.x - 4, point.y);
      await tab.mouse.move(point.x, point.y);
      await tab.mouse.move(point.x + 1, point.y);
      await tab.waitForTimeout(450);
      if (await tab.locator(card).count()) break;
    }
  }
  await tab.waitForTimeout(600);
  return tab.locator(card).first();
}

/** A line typed at the end of the document.  The editor closes a
 *  `\\begin` as it is typed, so the text is written whole and whatever
 *  the editor added after the caret is deleted. */
async function typeLine(tab: Page, text: string) {
  const editor = tab.locator(".cm-content");
  await editor.click();
  await tab.keyboard.press("Control+End");
  await tab.keyboard.type(`\n${text}`);
  await tab.keyboard.press("Shift+Control+End");
  await tab.keyboard.press("Delete");
  await tab.waitForTimeout(400);
}

/** Until the scan knows the label and which environment it sits in: the
 *  scan lands a moment after the typing, and a card drawn before it has
 *  the place alone. */
async function labelKnown(tab: Page, name: string) {
  if (!ctx) return;
  for (let tries = 0; tries < 60; tries += 1) {
    const answer = await fetch(`${ctx.base}/api/projects/${ctx.id}/symbols`, {
      headers: { "x-nexttex-token": ctx.token },
    }).then((r) => r.json()).catch(() => null);
    const label = (answer?.labels ?? []).find((l: any) => l.name === name);
    if (label?.env) break;
    await new Promise((r) => setTimeout(r, 500));
  }
  // The browser's copy of the symbols is refetched on a build; a reload
  // reads them now, with the typed text kept.
  await tab.reload();
  await tab.locator(".cm-editor").waitFor({ timeout: 30_000 });
  await tab.waitForTimeout(800);
}

/** main.tex with two of hyperref's empty-target warnings and one other,
 *  built, and the Build drawer open on them. */
async function noisyBuild(tab: Page) {
  if (!ctx) throw new Error("no project");
  fs.writeFileSync(path.join(ctx.root, "main.tex"), [
    "\\documentclass{article}",
    "\\begin{document}",
    "Text.",
    "\\PackageWarning{hyperref}{Suppressing link with empty target}",
    "\\PackageWarning{hyperref}{Suppressing link with empty target}",
    "\\PackageWarning{demo}{A warning worth keeping}",
    "\\end{document}",
    "",
  ].join("\n"));
  await showDrawer(tab, "build");
  await tab.getByTestId("build-rebuild").click();
  await tab.getByTestId("diagnostics").getByText(/Suppressing link with empty target/).first()
    .waitFor({ timeout: 60_000 });
}

const SURFACES: Record<string, Surface> = {
  "host-settings": {
    // "This install" with host mode on, as the direction page's "The
    // always-on host, in settings" draws it.
    open: async (tab) => {
      if (ctx) {
        await fetch(`${ctx.base}/api/host`, {
          method: "POST",
          headers: { "content-type": "application/json", "x-nexttex-token": ctx.token },
          body: JSON.stringify({ on: true }),
        });
      }
      const cog = tab.getByTestId("appearance").first();
      if ((await cog.getAttribute("aria-expanded")) !== "true") await cog.click();
      await tab.getByTestId("settings-group-install").click();
      await tab.getByTestId("host-code").waitFor({ timeout: 15_000 });
      return tab.getByTestId("settings-sheet");
    },
    close: async (tab) => {
      if (ctx) {
        await fetch(`${ctx.base}/api/host`, {
          method: "POST",
          headers: { "content-type": "application/json", "x-nexttex-token": ctx.token },
          body: JSON.stringify({ on: false }),
        });
      }
      await tab.keyboard.press("Escape");
    },
  },
  "host-people": {
    // The People drawer on an install that is itself the host.
    open: async (tab) => {
      if (ctx) {
        for (const [route, body] of [["/api/host", { on: true }], [`/api/projects/${ctx.id}/collab/share`, { name: "Lab node" }]] as const) {
          await fetch(`${ctx.base}${route}`, {
            method: "POST",
            headers: { "content-type": "application/json", "x-nexttex-token": ctx.token },
            body: JSON.stringify(body),
          });
        }
      }
      await showDrawer(tab, "people");
      await tab.getByTestId("you-host").waitFor({ timeout: 15_000 });
      return tab.getByTestId("drawer");
    },
  },
  "merge-conflict": {
    // Two versions of a paragraph kept by a merge, as the direction
    // page's "Two versions of a paragraph" draws them: written from
    // outside the way a pull would bring them in.
    open: async (tab) => {
      if (ctx) {
        const block = (id: string) => [
          `% ResearchTex: two versions of this paragraph were written apart. Keep one. {nexttex-conflict ${id}}`,
          `% Version from Alice {nexttex-conflict ${id} 1}`,
          "The decay is fitted with two exponentials, whose time constants differ by an order of magnitude.",
          "",
          `% Version from Bob {nexttex-conflict ${id} 2}`,
          "A double exponential fits the decay; the two time constants are an order of magnitude apart.",
          "",
          `% End of the two versions {nexttex-conflict ${id} end}`,
        ].join("\n");
        fs.writeFileSync(path.join(ctx.root, "main.tex"), [
          "\\section{Results}", "", "The measured signal falls after the pulse.", "", block("7f3a91"), "Table 1 lists the fitted values.", "",
        ].join("\n"));
      }
      await tab.getByTestId("conflict-head").first().waitFor({ timeout: 30_000 });
      await tab.mouse.move(10, 10);
      return tab.locator(".cm-editor");
    },
  },
  "math-hover": {
    open: (tab) => hoverAt(tab, "A gap of $E = mc^2$ appears.", "mc^2", ".nx-math-tooltip"),
    close: async (tab) => { await tab.mouse.move(10, 10); await tab.waitForTimeout(300); },
  },
  "equation-copied": {
    // The formula card after Copy as SVG: the two verbs, and the line
    // under them saying what happened.
    open: async (tab) => {
      await tab.context().grantPermissions(["clipboard-read", "clipboard-write"]);
      const card = await hoverAt(tab, "The decay $S(t) = A e^{-t/\\tau_1} + B e^{-t/\\tau_2}$ is fitted.", "S(t)", ".nx-math-tooltip");
      await card.hover();
      await card.getByTestId("equation-svg").click();
      await card.getByTestId("equation-said").filter({ hasText: "Copied" }).waitFor({ timeout: 30_000 });
      return card;
    },
    close: async (tab) => { await tab.mouse.move(10, 10); await tab.waitForTimeout(300); },
  },
  "image-hover": {
    // The figure's card over `\\includegraphics`, as the page draws it:
    // the same 1200 by 800 plot the Files drawer's card shows.
    open: async (tab) => {
      if (ctx) {
        fs.mkdirSync(path.join(ctx.root, "figures"), { recursive: true });
        fs.writeFileSync(path.join(ctx.root, "figures", "decay-fit.png"), pngOf(1200, 800));
      }
      await tab.locator('[role="tree"] [data-path="figures"]').waitFor({ timeout: 10_000 }).catch(() => undefined);
      const card = await hoverAt(tab, "See \\includegraphics[width=0.8\\linewidth]{figures/decay-fit} here.", "decay-fit", ".nx-figure-tooltip");
      await card.locator("img").waitFor({ timeout: 10_000 });
      return card;
    },
    close: escape,
  },
  "table-hover": {
    // The page's table: solvents, permittivity and lifetime, booktabs,
    // typed line by line as a writer types one, then hovered on a cell.
    open: async (tab) => {
      const editor = tab.locator(".cm-content");
      await editor.click();
      await tab.keyboard.press("Control+End");
      await tab.keyboard.type([
        "", "", "\\begin{tabular}{lcr}", "\\toprule",
        "Solvent & $\\varepsilon$ & $\\tau$ (ps) \\\\", "\\midrule",
        "Hexane & 1.9 & 12.4 \\\\", "Acetonitrile & 37.5 & 3.1 \\\\", "Water & 80.1 & 0.8 \\\\",
        "\\bottomrule", "\\end{tabular}",
      ].join("\n"));
      await tab.waitForTimeout(300);
      return hoverAt(tab, "Acetonitrile & 37.5", "Aceto", ".nx-table-tooltip", false);
    },
    close: escape,
  },
  "cite-hover": {
    open: (tab) => hoverAt(tab, "As shown by \\cite{knuth1984} once.", "knuth", ".nx-link-tooltip"),
    close: async (tab) => { await tab.mouse.move(10, 10); await tab.waitForTimeout(300); },
  },
  "ref-figure": {
    open: async (tab) => {
      if (ctx) {
        fs.mkdirSync(path.join(ctx.root, "figures"), { recursive: true });
        fs.writeFileSync(path.join(ctx.root, "figures", "decay-fit.png"), pngOf(1200, 800));
      }
      await typeLine(tab, "\\begin{figure}\\includegraphics{figures/decay-fit}\\caption{Potential energy surfaces of uracil along the ring-puckering coordinate.}\\label{fig:decay}\\end{figure}");
      await labelKnown(tab, "fig:decay");
      await tab.locator('[role="tree"] [data-path="figures"]').waitFor({ timeout: 10_000 }).catch(() => undefined);
      const card = await hoverAt(tab, "As Figure~\\ref{fig:decay} shows.", "fig:dec", ".nx-link-tooltip .nx-thumb img");
      await tab.locator(".nx-link-tooltip .nx-thumb img").waitFor({ timeout: 15_000 });
      return tab.locator(".nx-link-tooltip");
    },
    close: async (tab) => { await tab.mouse.move(10, 10); await tab.waitForTimeout(300); },
  },
  "ref-table": {
    open: async (tab) => {
      await typeLine(tab, "\\begin{table}\\caption{Excited-state lifetimes by solvent.}\\label{tab:rates}\\begin{tabular}{lcr}\\toprule Solvent & $\\varepsilon$ & $\\tau$ (ps) \\\\ \\midrule Hexane & 1.9 & 12.4 \\\\ Acetonitrile & 37.5 & 3.1 \\\\ Water & 80.1 & 0.8 \\\\ \\bottomrule\\end{tabular}\\end{table}");
      await labelKnown(tab, "tab:rates");
      await hoverAt(tab, "See Table~\\ref{tab:rates} for the rates.", "tab:rat", ".nx-link-tooltip table.nx-table");
      await tab.locator(".nx-link-tooltip table.nx-table").waitFor({ timeout: 15_000 });
      await tab.waitForTimeout(400);
      return tab.locator(".nx-link-tooltip");
    },
    close: async (tab) => { await tab.mouse.move(10, 10); await tab.waitForTimeout(300); },
  },
  "ref-equation": {
    open: async (tab) => {
      await typeLine(tab, "\\begin{equation}i\\hbar\\frac{\\partial\\Psi}{\\partial t} = \\hat H\\Psi \\label{eq:tdse}\\end{equation}");
      await labelKnown(tab, "eq:tdse");
      await hoverAt(tab, "From \\eqref{eq:tdse} it follows.", "eq:td", ".nx-link-tooltip .katex");
      await tab.locator(".nx-link-tooltip .katex").waitFor({ timeout: 15_000 });
      return tab.locator(".nx-link-tooltip");
    },
    close: async (tab) => { await tab.mouse.move(10, 10); await tab.waitForTimeout(300); },
  },
  "tab-menu": {
    open: async (tab) => {
      await tab.locator('[data-tab][aria-current="true"], [data-tab].nx-tab-on, [data-tab]').first().click({ button: "right" });
      return tab.getByTestId("tab-menu");
    },
    close: escape,
  },
  "preview-menu": {
    open: async (tab) => {
      await tab.getByTestId("add-preview").click();
      return tab.getByTestId("preview-menu");
    },
    close: escape,
  },
  "preview-tab-menu": {
    open: async (tab) => {
      await tab.locator("[data-preview-tab]").first().click({ button: "right" });
      return tab.getByTestId("preview-tab-menu");
    },
    close: escape,
  },
  "drawer-download": {
    open: async (tab) => {
      await showDrawer(tab, "download");
      await tab.locator('[data-testid="download-row"][data-document="main.tex"]').waitFor();
      return tab.getByTestId("drawer");
    },
    close: async (tab) => { await showDrawer(tab, "files"); },
  },
  "drawer-download-empty": {
    // Nothing built yet: the chips wait.  The harness cannot unbuild a
    // document, so this is read from the not-yet-built second document.
    open: async (tab) => {
      await tab.getByTestId("bar-files").click().catch(() => undefined);
      if (ctx) {
        await fetch(`${ctx.base}/api/projects/${ctx.id}/file`, {
          method: "PUT",
          headers: { "content-type": "application/json", "x-nexttex-token": ctx.token },
          body: JSON.stringify({ path: "cover-letter.tex", text: "\\documentclass{article}\n\\begin{document}\nDear editor.\n\\end{document}\n", compile: false, create: true }),
        });
      }
      await showDrawer(tab, "download");
      await tab.locator('[data-testid="download-row"][data-document="cover-letter.tex"]').waitFor({ timeout: 20_000 });
      return tab.getByTestId("drawer");
    },
    close: async (tab) => { await showDrawer(tab, "files"); },
  },
  "prompt-menu": {
    open: async (tab) => {
      const composer = tab.locator("textarea");
      await composer.click();
      await composer.fill("/");
      await tab.waitForTimeout(200);
      return tab.getByTestId("prompt-menu");
    },
    close: async (tab) => {
      // Not Escape: in an empty composer Escape folds the whole column.
      await tab.locator("textarea").fill("");
      await tab.locator(".cm-content").click();
      await tab.waitForTimeout(150);
    },
  },
  "composer-menu": {
    open: async (tab) => {
      await tab.getByTestId("model-open").click();
      return tab.getByTestId("composer-menu");
    },
    close: escape,
  },
  palette: {
    open: async (tab) => {
      await tab.keyboard.press("Control+k");
      await tab.getByTestId("palette-input").fill("rebu");
      await tab.waitForTimeout(150);
      return tab.getByTestId("palette");
    },
    close: escape,
  },
  settings: {
    // On How it looks, as the page draws it.
    open: async (tab) => {
      await tab.getByTestId("appearance").click();
      await tab.getByTestId("settings-group-look").click();
      return tab.getByTestId("settings-sheet");
    },
    close: escape,
  },
  "settings-science": {
    // While you write with spelling on, as "Science terms in the spell
    // checker" draws it: Science terms under Variety, on.
    open: async (tab) => {
      await tab.getByTestId("appearance").click();
      await tab.getByTestId("settings-group-write").click();
      await tab.getByTestId("spelling-on").click();
      await tab.getByTestId("science-on").click();
      return tab.getByTestId("settings-sheet");
    },
    close: escape,
  },
  "settings-science-off": {
    // The same, with Science terms turned off.
    open: async (tab) => {
      await tab.getByTestId("appearance").click();
      await tab.getByTestId("settings-group-write").click();
      await tab.getByTestId("spelling-on").click();
      await tab.getByTestId("science-off").click();
      return tab.getByTestId("settings-sheet");
    },
    close: async (tab) => {
      await tab.getByTestId("science-on").click();
      await escape(tab);
    },
  },
  "settings-project": {
    open: async (tab) => {
      await tab.getByTestId("appearance").click();
      await tab.getByTestId("settings-group-project").click();
      return tab.getByTestId("settings-sheet");
    },
    close: escape,
  },
  "settings-contact": {
    // "Reference lookups and hidden warnings" (#lookups), drawing 1: the
    // contact row in This install, an address typed and not yet saved.
    open: async (tab) => {
      await tab.getByTestId("appearance").click();
      await tab.getByTestId("settings-group-install").click();
      await tab.getByTestId("settings-contact-field").fill("a.writer@uni.ac.uk");
      return tab.getByTestId("settings-contact");
    },
    close: escape,
  },
  "papers-unchecked": {
    // #lookups, drawing 2: a check Crossref refused part of.
    open: async (tab) => {
      await tab.route("**/library/verify", (route) =>
        route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            checked: 252, by_hand: [], report: "", retry_after: 95, refusing: ["Crossref"],
            problems: [{ key: "Kumar2020", issues: ["title mismatch (62%) for doi:10.1021/acs.jpca.0c01234"] }],
            unchecked: ["Cachon2021", "Smith2019", "Lee2020", ...Array.from({ length: 37 }, (_, at) => `k${at}`)],
          }),
        }),
      );
      await showDrawer(tab, "papers");
      await tab.getByTestId("papers-verify").click();
      await tab.getByTestId("papers-unchecked").waitFor();
      return tab.getByTestId("papers-report");
    },
  },
  "build-hide-open": {
    // #lookups, drawing 3a: a build warning opened, with Hide under it.
    open: async (tab) => {
      await noisyBuild(tab);
      const row = tab.getByTestId("diagnostics").locator("div.group")
        .filter({ hasText: "Suppressing link with empty target" }).first();
      await row.getByText("Suppressing link with empty target").click();
      await tab.mouse.move(0, 0);
      return tab.getByTestId("drawer");
    },
  },
  "build-hidden-note": {
    // #lookups, drawing 3b: the note once two are hidden.
    open: async (tab) => {
      await noisyBuild(tab);
      const row = tab.getByTestId("diagnostics").locator("div.group")
        .filter({ hasText: "Suppressing link with empty target" }).first();
      await row.getByText("Suppressing link with empty target").click();
      await row.getByTestId("diagnostic-hide").click();
      await tab.getByTestId("build-hidden").waitFor();
      await tab.mouse.move(0, 0);
      return tab.getByTestId("drawer");
    },
  },
  "settings-hidden-warnings": {
    // #lookups, drawing 3c: the list in This project.
    open: async (tab) => {
      if (ctx) {
        await fetch(`${ctx.base}/api/projects/${ctx.id}/settings`, {
          method: "POST",
          headers: { "content-type": "application/json", "x-nexttex-token": ctx.token },
          body: JSON.stringify({ hiddenWarnings: {
            "chapter1-standalone.tex": ["Suppressing link with empty target"] } }),
        });
      }
      await tab.getByTestId("appearance").click();
      await tab.getByTestId("settings-group-project").click();
      return tab.getByTestId("settings-hidden-warnings");
    },
    close: escape,
  },
  "settings-language": {
    // This project with a German preamble: the row's suggestion.
    open: async (tab) => {
      if (ctx) {
        const main = path.join(ctx.root, "main.tex");
        const text = fs.readFileSync(main, "utf8");
        if (!text.includes("ngerman")) {
          fs.writeFileSync(main, text.replace(/(\\documentclass[^\n]*\n)/, "$1\\usepackage[ngerman]{babel}\n"));
        }
        await tab.waitForTimeout(1500);
      }
      await tab.getByTestId("appearance").click();
      await tab.getByTestId("settings-group-project").click();
      await tab.getByText("Suggested by").waitFor({ timeout: 15_000 });
      return tab.getByTestId("settings-sheet");
    },
    close: escape,
  },
  "settings-narrow": {
    // Below 720 px: the groups as a row of segments above the rows.
    open: async (tab) => {
      await tab.setViewportSize({ width: 600, height: 800 });
      await tab.getByTestId("appearance").click();
      await tab.getByTestId("settings-group-write").click();
      return tab.getByTestId("settings-sheet");
    },
    close: async (tab) => {
      await escape(tab);
      await tab.setViewportSize({ width: 1600, height: 1000 });
    },
  },
  share: {
    open: async (tab) => {
      // Sharing lives in the People drawer since the frame run; the bar's
      // Share button this pressed is gone.
      await showDrawer(tab, "people");
      return tab.getByTestId("share-panel");
    },
    close: async (tab) => showDrawer(tab, "files"),
  },
  access: {
    open: async (tab) => {
      await tab.getByTestId("appearance").click();
      await tab.getByTestId("settings-group-install").click();
      await tab.getByTestId("open-access").click();
      return tab.getByTestId("access-card");
    },
    close: escape,
  },
  "spelling-menu": {
    open: async (tab) => {
      // The checker is off by default; the settings sheet turns it on.
      await tab.getByTestId("appearance").first().click();
      await tab.getByTestId("settings-group-write").click();
      await tab.getByTestId("spelling-on").click();
      await tab.keyboard.press("Escape");
      const editor = tab.locator(".cm-content");
      await editor.click();
      await tab.keyboard.press("Control+End");
      await tab.keyboard.type("\n\nThe spaceing is wrong.\n");
      const word = tab.locator(".nx-misspelled").first();
      await word.waitFor({ timeout: 20_000 });
      await word.click({ button: "right" });
      return tab.getByTestId("spelling-menu");
    },
    close: escape,
  },
  completions: {
    open: async (tab) => {
      const editor = tab.locator(".cm-content");
      await editor.click();
      await tab.keyboard.press("Control+End");
      await tab.keyboard.type("\n\\sec");
      await tab.waitForTimeout(600);
      return tab.locator(".cm-tooltip-autocomplete");
    },
    close: escape,
  },
  selection: {
    open: async (tab) => {
      const editor = tab.locator(".cm-content");
      await editor.click();
      await tab.keyboard.press("Control+Home");
      await tab.keyboard.press("Shift+ArrowDown");
      await tab.keyboard.press("Shift+ArrowDown");
      await tab.waitForTimeout(500);
      return tab.getByTestId("selection-actions");
    },
    close: escape,
  },
  "file-menu": {
    open: async (tab) => {
      await tab.getByLabel("Actions for main.tex").click({ force: true });
      return tab.getByTestId("file-menu");
    },
    close: escape,
  },
  // The right-click menus, each opened at the pointer as the direction
  // page's "Right-click menus" section draws it, and photographed with the
  // window around it so the menu is seen where it opened.
  "rc-tree-row": {
    open: async (tab) => {
      await showDrawer(tab, "files");
      const row = tab.locator('[role="tree"] [data-path="main.tex"]');
      const box = (await row.boundingBox())!;
      await tab.mouse.click(box.x + 60, box.y + box.height / 2, { button: "right" });
      await tab.getByTestId("file-menu").waitFor();
      return tab.locator(".nx-shell");
    },
    close: escape,
  },
  "rc-tree-root": {
    open: async (tab) => {
      await showDrawer(tab, "files");
      const tree = tab.locator('[role="tree"]');
      const box = (await tree.boundingBox())!;
      await tab.mouse.click(box.x + 60, box.y + box.height - 120, { button: "right" });
      await tab.getByTestId("tree-root-menu").waitFor();
      return tab.locator(".nx-shell");
    },
    close: escape,
  },
  "rc-tab-background": {
    open: async (tab) => {
      await showDrawer(tab, "files");
      await tab.locator('[role="tree"] [data-path="supplement.tex"]').click();
      await tab.locator('[role="tree"] [data-path="main.tex"]').click();
      await tab.locator('[data-tab][data-path="supplement.tex"]').click({ button: "right" });
      await tab.getByTestId("tab-menu").waitFor();
      return tab.locator(".nx-shell");
    },
    close: escape,
  },
  "rc-projects-row": {
    open: async (tab) => {
      await tab.getByTestId("switch-project").click();
      await tab.getByText("Projects", { exact: true }).waitFor();
      const row = tab.getByTestId("project-row").first();
      const box = (await row.boundingBox())!;
      await tab.mouse.click(box.x + 120, box.y + box.height / 2, { button: "right" });
      await tab.getByTestId("row-menu").waitFor();
      return tab.locator(".nx-projects");
    },
    close: async (tab) => {
      await escape(tab);
      await tab.getByTestId("project-row").first().click();
      await tab.locator(".cm-editor").waitFor({ timeout: 30_000 });
    },
  },
  "rc-page": {
    open: async (tab) => {
      const canvas = tab.locator(".nx-page canvas:visible").first();
      await canvas.waitFor({ timeout: 45_000 });
      const box = (await canvas.boundingBox())!;
      await tab.mouse.click(box.x + box.width / 2, box.y + box.height * 0.3, { button: "right" });
      await tab.getByTestId("pdf-context-menu").waitFor();
      return tab.locator(".nx-shell");
    },
    close: escape,
  },
  "rc-comment-row": {
    open: async (tab) => {
      await aComment(tab);
      await showDrawer(tab, "comments");
      await tab.getByTestId("comment-row-open").first().click({ button: "right" });
      await tab.getByTestId("comment-row-menu").waitFor();
      return tab.locator(".nx-shell");
    },
    close: escape,
  },
  "rc-trash-row": {
    open: async (tab) => {
      await showDrawer(tab, "files");
      await tab.getByLabel("Actions for appendix.tex").click({ force: true });
      await tab.getByRole("tree").getByRole("button", { name: "Move to trash", exact: true }).click();
      await showDrawer(tab, "trash");
      const entry = tab.getByTestId("trash-entry").first();
      await entry.waitFor({ timeout: 10_000 });
      await entry.click({ button: "right", position: { x: 60, y: 10 } });
      await tab.getByTestId("trash-row-menu").waitFor();
      return tab.locator(".nx-shell");
    },
    close: escape,
  },
  "rc-version-row": {
    open: async (tab) => {
      // A typed change, so there is a version to right-click.
      await tab.locator(".cm-content").click();
      await tab.keyboard.press("Control+Home");
      await tab.keyboard.press("End");
      await tab.keyboard.type(" Revised.");
      await tab.waitForTimeout(2500);
      await tab.getByLabel("Actions for main.tex").click({ force: true });
      await tab.getByRole("tree").getByRole("button", { name: "History", exact: true }).click();
      const row = tab.getByTestId("version").first();
      await row.waitFor({ timeout: 20_000 });
      await row.click({ button: "right", position: { x: 60, y: 10 } });
      await tab.getByTestId("version-row-menu").waitFor();
      return tab.locator(".nx-shell");
    },
    close: async (tab) => {
      await escape(tab);
      await tab.getByLabel("Close the history").click().catch(() => undefined);
    },
  },
  "papers-chooser": {
    open: async (tab) => {
      await tab.getByLabel("Actions for references.bib").click({ force: true });
      await tab.getByRole("button", { name: /Add papers from a folder/ }).click();
      return tab.getByTestId("papers-chooser");
    },
    close: escape,
  },
  upload: {
    open: async (tab) => {
      await tab.locator("#nx-upload").setInputFiles([
        { name: "spectrum.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.4\n") },
        { name: "main.tex", mimeType: "text/plain", buffer: Buffer.from("\\section{Again}\n") },
        { name: "notes.md", mimeType: "text/markdown", buffer: Buffer.from("# notes\n") },
      ]);
      return tab.getByTestId("upload-staging");
    },
    close: escape,
  },
  "projects": {
    // The list as the screen: the app bar, the head, three rows with one
    // under the pointer, and the other ways in open.
    open: async (tab) => {
      if (ctx) {
        // Two more projects, so the list is a list: the seeded folder
        // copied under a new name and registered.
        for (const name of ["thesis", "applications"]) {
          const root = `${ctx.root}-${name}`;
          if (!fs.existsSync(root)) fs.cpSync(ctx.root, root, { recursive: true });
          await fetch(`${ctx.base}/api/projects`, {
            method: "POST",
            headers: { "content-type": "application/json", "x-nexttex-token": ctx.token },
            body: JSON.stringify({ path: root }),
          }).catch(() => undefined);
        }
      }
      await tab.getByTestId("switch-project").click();
      await tab.getByText("Projects", { exact: true }).waitFor();
      await tab.getByTestId("project-row").first().hover();
      await tab.getByTestId("ways-open").click();
      await tab.getByTestId("ways-menu").waitFor();
      return tab.locator(".nx-projects");
    },
    close: async (tab) => {
      await escape(tab);
      await tab.getByTestId("project-row").first().click();
      await tab.locator(".cm-editor").waitFor({ timeout: 30_000 });
    },
  },
  "projects-row-more": {
    // A row under the pointer with its two actions, Share and More, and
    // More's menu open: the downloads, Archive, and the trash last.
    open: async (tab) => {
      await tab.getByTestId("switch-project").click();
      await tab.getByText("Projects", { exact: true }).waitFor();
      const row = tab.getByTestId("project-row").first();
      await row.hover();
      await row.getByTestId("row-more").click();
      await tab.getByTestId("row-menu").waitFor();
      return tab.locator(".nx-projects");
    },
    close: async (tab) => {
      await escape(tab);
      await tab.getByTestId("project-row").first().click();
      await tab.locator(".cm-editor").waitFor({ timeout: 30_000 });
    },
  },
  "projects-new": {
    open: async (tab) => {
      await tab.getByTestId("switch-project").click();
      await tab.getByText("Projects", { exact: true }).waitFor();
      await tab.getByTestId("new-project").click();
      await tab.getByPlaceholder("What is it called?").fill("Nonadiabatic dynamics review");
      return tab.locator(".nx-projects");
    },
    close: async (tab) => {
      await escape(tab);
      await tab.getByTestId("project-row").first().click();
      await tab.locator(".cm-editor").waitFor({ timeout: 30_000 });
    },
  },
  "projects-share": {
    open: async (tab) => {
      // Shared through the route first, as the page drew it: the sheet
      // in its shared state, with the invite field and Stop sharing.
      await tab.request.post(`${ctx!.base}/api/projects/${ctx!.id}/collab/share`, {
        data: { name: "Dakshitha" },
      });
      await tab.getByTestId("switch-project").click();
      await tab.getByText("Projects", { exact: true }).waitFor();
      const row = tab.getByTestId("project-row").first();
      await row.hover();
      await row.getByTestId("row-share").click();
      const sheet = tab.getByTestId("share-panel");
      await sheet.getByTestId("make-invite").click();
      await sheet.getByTestId("invite-text").waitFor();
      return tab.locator(".nx-projects");
    },
    close: async (tab) => {
      await escape(tab);
      await tab.getByTestId("project-row").first().click();
      await tab.locator(".cm-editor").waitFor({ timeout: 30_000 });
    },
  },
  "agent-sheet": {
    open: async (tab) => {
      await tab.getByTestId("switch-project").click();
      await tab.getByText("Projects", { exact: true }).waitFor();
      await tab.getByTestId("set-up-agent").click();
      await tab.getByTestId("agent-sheet").waitFor();
      return tab.locator(".nx-projects");
    },
    close: async (tab) => {
      await escape(tab);
      await tab.getByTestId("project-row").first().click();
      await tab.locator(".cm-editor").waitFor({ timeout: 30_000 });
    },
  },
  /* The projects with the way to the two views beside the heading.  The
     harness has one project; a second, archived or trashed through the
     route, is copied beside it so the list has a row in each state. */
  "projects-views": {
    open: async (tab) => {
      await seedState(tab, "archived", "thesis-2025");
      await seedState(tab, "trashed", "aims-2023");
      await tab.getByTestId("switch-project").click();
      await tab.getByText("Projects", { exact: true }).waitFor();
      await tab.getByTestId("view-archived").waitFor();
      return tab.locator(".nx-projects");
    },
    close: async (tab) => {
      await tab.getByTestId("project-row").first().click();
      await tab.locator(".cm-editor").waitFor({ timeout: 30_000 });
    },
  },
  "projects-archived": {
    open: async (tab) => {
      await seedState(tab, "archived", "thesis-2025");
      await seedState(tab, "archived", "resumes-2024");
      await tab.getByTestId("switch-project").click();
      await tab.getByText("Projects", { exact: true }).waitFor();
      await tab.getByTestId("view-archived").click();
      await tab.getByTestId("project-row").first().hover();
      return tab.locator(".nx-projects");
    },
    close: async (tab) => {
      await tab.getByTestId("view-back").click();
      await tab.getByTestId("project-row").first().click();
      await tab.locator(".cm-editor").waitFor({ timeout: 30_000 });
    },
  },
  "projects-trash": {
    open: async (tab) => {
      await seedState(tab, "trashed", "aims-2023");
      await seedState(tab, "trashed", "scratch");
      await tab.getByTestId("switch-project").click();
      await tab.getByText("Projects", { exact: true }).waitFor();
      await tab.getByTestId("view-trash").click();
      const rows = tab.getByTestId("project-row");
      await rows.first().hover();
      await rows.nth(1).getByTestId("row-delete").click();
      await rows.first().hover();
      return tab.locator(".nx-projects");
    },
    close: async (tab) => {
      await tab.getByTestId("view-back").click();
      await tab.getByTestId("project-row").first().click();
      await tab.locator(".cm-editor").waitFor({ timeout: 30_000 });
    },
  },
  "projects-lock": {
    // The lock's hover card on the app bar, over the list.
    open: async (tab) => {
      await tab.getByTestId("switch-project").click();
      await tab.getByText("Projects", { exact: true }).waitFor();
      await tab.getByTestId("password-nudge").hover();
      await tab.getByTestId("password-card").waitFor();
      return tab.locator(".nx-projects");
    },
    close: async (tab) => {
      await tab.mouse.move(400, 400);
      await tab.getByTestId("project-row").first().click();
      await tab.locator(".cm-editor").waitFor({ timeout: 30_000 });
    },
  },
  "projects-join-offer": {
    // The join sheet holding an offer: the join's answer played back, as
    // moved-project.spec.ts does for a rejoin, since a second ResearchTex is
    // not here.  Nothing on disk moves.
    open: async (tab) => {
      const home = `${path.dirname(ctx!.root)}/thesis`;
      await tab.route("**/api/collab/join", (route) =>
        route.fulfill({
          json: {
            ok: true, token: "played-back", path: home, existing: false,
            files: [
              { path: "main.tex", kind: "text", size: 18_400, refused: false, outcome: "same" },
              { path: "chapters/01-introduction.tex", kind: "text", size: 41_000, refused: false, outcome: "same" },
              { path: "references.bib", kind: "text", size: 9_200, refused: false, outcome: "same" },
              { path: "figures/decay-fit.png", kind: "binary", size: 144_000, refused: false, outcome: "same" },
            ],
          },
        }),
      );
      await tab.getByTestId("switch-project").click();
      await tab.getByText("Projects", { exact: true }).waitFor();
      await tab.getByTestId("ways-open").click();
      await tab.getByRole("menuitem", { name: /Join a shared project/ }).click();
      await tab.getByTestId("invite-input").fill("nexttex-share-v1-eyJzaGFyZSI6ImE5ZjMiLCJzZWNyZXQiOiI3YjJlIn0");
      await tab.getByPlaceholder(/A folder to put it in/).fill(home);
      await tab.getByRole("button", { name: "Join", exact: true }).click();
      await tab.getByTestId("join-offer").waitFor({ timeout: 10_000 });
      return tab.locator(".nx-projects");
    },
    close: async (tab) => {
      await tab.getByTestId("discard-join").click().catch(() => undefined);
      await escape(tab);
      await tab.unroute("**/api/collab/join");
      await tab.getByTestId("project-row").first().click();
      await tab.locator(".cm-editor").waitFor({ timeout: 30_000 });
    },
  },
  tutorial: {
    // From the settings sheet's foot, over the editor.
    open: async (tab) => {
      await tab.getByTestId("appearance").first().click();
      await tab.getByTestId("tutorial-open").click();
      const panel = tab.getByTestId("tutorial");
      await panel.waitFor();
      await tab.getByTestId("tutorial-contents").click();
      await tab.waitForTimeout(200);
      return panel;
    },
    close: escape,
  },
  "screen-guide": {
    open: async (tab) => {
      await tab.getByTestId("switch-project").click();
      await tab.getByText("Projects", { exact: true }).waitFor();
      await tab.getByTestId("about-screen").click();
      await tab.getByTestId("screen-guide").waitFor();
      return tab.locator(".nx-projects");
    },
    close: async (tab) => {
      await escape(tab);
      await tab.getByTestId("project-row").first().click();
      await tab.locator(".cm-editor").waitFor({ timeout: 30_000 });
    },
  },
  "drawer-trash-why": {
    // An ordinary entry and one followed from a peer, written as the store
    // writes them; section 65.
    open: async (tab) => {
      const trash = path.join(ctx!.root, ".nexttex", "trash");
      fs.mkdirSync(trash, { recursive: true });
      const now = Date.now();
      const line = (id: string, where: string, extra: object) =>
        JSON.stringify({ id, at: now, by: "you", path: where, kind: "file",
          files: [{ path: where, bytes: 12 }], dirs: [], ...extra });
      fs.writeFileSync(path.join(trash, "entries.jsonl"), [
        line("t1a2b3c", "old-intro.tex", {}),
        line("t4d5e6f", "figures/draft-figure.png", { source: "peer", why: "a collaborator deleted it" }),
        line("t7a8b9c", "notes.md", { source: "rejoin", why: "replaced when rejoining the share" }),
      ].join("\n") + "\n");
      await showDrawer(tab, "trash");
      await tab.getByTestId("trash-entry").first().waitFor();
      return tab.getByTestId("drawer");
    },
  },
  "update-failed": {
    // A check that could not reach the repository, with git's own long
    // words; section 65.
    open: async (tab) => {
      await tab.route("**/api/update*", (route) => route.fulfill({
        status: 200, contentType: "application/json",
        body: JSON.stringify({
          checkout: true, checked: false, head: "abc1234", behind: 0, changing: 0,
          commits: [], dirty: [], rebuild: false, build_ok: true, build_reason: "",
          can_update: false, reason: "could not reach the repository", restart: "manual",
          error: "fatal: unable to access 'https://github.com/ManeeshPyla97/ResearchTex/': Could not resolve host: github.com",
          updating: false, phase: "",
        }),
      }));
      await tab.getByTestId("switch-project").click();
      await tab.getByText("Projects", { exact: true }).waitFor();
      await tab.getByTestId("update-open").click();
      await tab.getByTestId("update-unchecked").waitFor();
      await tab.waitForTimeout(300);
      return tab.getByTestId("update-sheet");
    },
    close: async (tab) => {
      await tab.unroute("**/api/update*");
      await escape(tab);
      await tab.getByTestId("project-row").first().click();
      await tab.locator(".cm-editor").waitFor({ timeout: 30_000 });
    },
  },
  "comment-toolbar": {
    open: async (tab) => {
      await commentSentence(tab);
      await tab.getByTestId("selection-actions").waitFor();
      return tab.getByTestId("editor-host");
    },
    close: escape,
  },
  "comment-composer": {
    open: async (tab) => {
      await commentSentence(tab);
      await tab.getByTestId("selection-comment").click();
      await tab.getByRole("textbox", { name: "Comment" }).fill("Is this assignment ours or from Schuurman 2018?");
      return tab.getByTestId("editor-host");
    },
    close: escape,
  },
  "comment-thread": {
    open: async (tab) => {
      await commentSentence(tab);
      await tab.getByTestId("selection-comment").click();
      await tab.getByRole("textbox", { name: "Comment" }).fill("Which solvent is the slow one?");
      await tab.keyboard.press("Control+Enter");
      await tab.locator(".cm-content .nx-comment").last().waitFor();
      await tab.locator(".nx-comment-gutter .nx-comment-icon").last().click();
      await tab.getByTestId("comment-thread").waitFor();
      return tab.getByTestId("editor-host");
    },
    close: escape,
  },
  "comment-preview": {
    // Its own thread: it used to hover the one "comment-thread" left
    // behind, and failed whenever it was rendered alone (Q-056).
    open: async (tab) => {
      await aComment(tab);
      await tab.locator(".cm-content .nx-comment").last().hover();
      await tab.getByTestId("comment-preview").waitFor();
      return tab.getByTestId("editor-host");
    },
  },
  "drawer-comments": {
    open: async (tab) => {
      await aComment(tab);
      await showDrawer(tab, "comments");
      await tab.getByTestId("comment-row").first().waitFor();
      return tab.getByTestId("drawer");
    },
  },
  "update-sheet": {
    // The harness's instance is not a checkout, so the sheet's reachable
    // state is that sentence, not the waiting update the page draws.
    open: async (tab) => {
      await tab.getByTestId("switch-project").click();
      await tab.getByText("Projects", { exact: true }).waitFor();
      await tab.getByTestId("update-open").click();
      await tab.getByTestId("update-sheet").waitFor();
      await tab.waitForTimeout(400);
      return tab.locator(".nx-projects");
    },
    close: async (tab) => {
      await escape(tab);
      await tab.getByTestId("project-row").first().click();
      await tab.locator(".cm-editor").waitFor({ timeout: 30_000 });
    },
  },
  offline: {
    // The server not answering: the status call refused, then a reload.
    open: async (tab) => {
      await tab.route("**/api/agent/status", (route) => route.abort());
      await tab.reload();
      await tab.getByTestId("offline-screen").waitFor({ timeout: 20_000 });
      return tab.getByTestId("offline-screen");
    },
    close: async (tab) => {
      await tab.unroute("**/api/agent/status");
      await tab.goto(`${ctx!.base}/?token=${ctx!.token}`);
      await tab.locator('.cm-editor, [data-testid="project-row"]').first().waitFor({ timeout: 30_000 });
      if (!(await tab.locator(".cm-editor").count())) {
        await tab.getByTestId("project-row").first().click();
        await tab.locator(".cm-editor").waitFor({ timeout: 30_000 });
      }
    },
  },
  "folder-picker": {
    open: async (tab) => {
      await tab.getByTestId("switch-project").click();
      await tab.getByTestId("new-project").click();
      await tab.getByTestId("browse-folder").click();
      return tab.getByTestId("folder-picker");
    },
    close: async (tab) => {
      // Back into the project from the list: leaving it is not a history
      // entry, so there is nothing to go back to. Two Escapes: the
      // picker's, then the sheet's.
      await escape(tab);
      await escape(tab);
      await tab.getByTestId("project-row").first().click();
      await tab.locator(".cm-editor").waitFor({ timeout: 30_000 });
      await tab.waitForTimeout(500);
    },
  },
  permission: {
    open: async (tab) => {
      // The fake Claude's "permission" script asks before it runs.
      // The folder picker before this went to the projects screen and
      // back, and the project takes a moment to be a workspace again.
      await tab.locator(".cm-editor").waitFor({ timeout: 30_000 });
      const composer = tab.locator("textarea");
      await composer.click();
      await composer.fill("#script:permission\nRun something.");
      await tab.getByRole("button", { name: "Send" }).click();
      const card = tab.getByTestId("permission-card");
      await card.waitFor({ timeout: 20_000 });
      await tab.waitForTimeout(500);
      return card;
    },
    close: async (tab) => {
      await tab.getByTestId("deny").click().catch(() => {});
      await tab.waitForTimeout(300);
    },
  },
  "drawer-build-empty": {
    // A document with nothing to say about it: the state line and the
    // sentence saying what building is, above the foot.
    open: async (tab) => {
      // Typed, since the editor holds the document open and a file written
      // from outside would race it.
      const editor = tab.locator(".cm-content");
      await editor.click();
      await tab.keyboard.press("Control+a");
      // The environment closes itself as it is typed, so the end is not
      // typed twice.
      await tab.keyboard.type("\\documentclass{article}\n\\begin{document}\nHello.");
      await tab.waitForTimeout(2500);
      // Read again from the server: the lint of the old text lingers in
      // this window until the next scan, and the drawer is about the
      // document as it is.
      await tab.reload();
      await tab.locator(".cm-editor").waitFor({ timeout: 30_000 });
      await showDrawer(tab, "build");
      await tab.getByTestId("build-empty").waitFor({ timeout: 60_000 });
      return tab.getByTestId("drawer");
    },
    close: async (tab) => { await showDrawer(tab, "files"); },
  },
  "drawer-build": {
    // A bad command and a missing citation, so the tray has an error, a
    // "Start here" card and a warning, as the page draws it.
    open: async (tab) => {
      // Inside the document: after the first line, which is a comment.
      // Past \end{document} LaTeX reads nothing, and no error would come.
      const editor = tab.locator(".cm-content");
      await editor.click();
      await tab.keyboard.press("Control+Home");
      await tab.keyboard.press("End");
      await tab.keyboard.type("\n\\badcommand{x} and \\cite{nothere}\n");
      await tab.getByTestId("status").waitFor();
      await tab.waitForFunction(() => /error|warn/.test(document.querySelector("[data-testid=status]")?.getAttribute("data-state") ?? ""), null, { timeout: 60_000 });
      await tab.getByTestId("status").click();
      const tray = tab.getByTestId("diagnostics");
      await tray.waitFor();
      await tray.getByRole("button", { name: /badcommand|Undefined/i }).first().click().catch(() => undefined);
      await tab.waitForTimeout(300);
      return tab.getByTestId("drawer");
    },
    close: async (tab) => {
      await showDrawer(tab, "files");
      const editor = tab.locator(".cm-content");
      await editor.click();
      await tab.keyboard.press("Control+Home");
      await tab.keyboard.press("ArrowDown");
      await tab.keyboard.press("Shift+End");
      await tab.keyboard.press("Backspace");
      await tab.keyboard.press("Backspace");
    },
  },
  history: {
    // A typed change so there are two versions, the panel from the row's
    // menu, and a version chosen so the banner shows.
    open: async (tab) => {
      const editor = tab.locator(".cm-content");
      await editor.click();
      await tab.keyboard.press("Control+Home");
      await tab.keyboard.press("End");
      await tab.keyboard.type(" Revised.");
      await tab.waitForTimeout(2500);
      await tab.getByLabel("Actions for main.tex").click({ force: true });
      await tab.getByRole("tree").getByRole("button", { name: "History", exact: true }).click();
      const panel = tab.getByTestId("history-panel");
      await panel.waitFor();
      await tab.getByTestId("version").last().waitFor({ timeout: 20_000 });
      await tab.getByTestId("version").last().click();
      await tab.getByTestId("viewing-banner").waitFor();
      await tab.getByTestId("version").first().hover();
      await tab.waitForTimeout(300);
      return tab.locator(".nx-shell");
    },
    close: async (tab) => {
      await tab.getByRole("button", { name: "Back to now" }).click().catch(() => undefined);
      await tab.getByLabel("Close the history").click().catch(() => undefined);
    },
  },
  "pdf-view-menu": {
    // The preview with the page dark and the View menu open over its foot.
    open: async (tab) => {
      await tab.locator(".nx-page canvas").first().waitFor({ timeout: 45_000 });
      await tab.getByTestId("pdf-view").click();
      await tab.getByTestId("pdf-dark").click();
      await tab.waitForTimeout(1500);
      await tab.getByTestId("pdf-view").click();
      await tab.getByTestId("pdf-view-menu").waitFor();
      return tab.getByTestId("preview-footer").locator("xpath=..");
    },
    close: async (tab) => {
      await tab.keyboard.press("Escape");
      await tab.getByTestId("pdf-view").click();
      await tab.getByTestId("pdf-dark").click();
    },
  },
  "grammar-menu": {
    // A repeated word found by Harper, its dashed line, and the menu with
    // Harper's sentence at its head, beside a misspelling's dotted line.
    open: async (tab) => {
      await tab.getByTestId("appearance").click();
      await tab.getByTestId("settings-group-write").click();
      await tab.getByTestId("grammar-on").click();
      await tab.getByTestId("spelling-on").click();
      await tab.keyboard.press("Escape");
      await typeLine(tab, "In all three solvents the the decay is consistant with one intersection.");
      await tab.locator(".nx-grammar").first().waitFor({ timeout: 45_000 });
      await tab.locator(".nx-grammar").first().click({ button: "right" });
      await tab.getByTestId("spelling-menu").waitFor();
      await tab.waitForTimeout(300);
      return tab.getByTestId("editor-host");
    },
    close: async (tab) => {
      await tab.keyboard.press("Escape");
      await tab.getByTestId("appearance").click();
      await tab.getByTestId("settings-group-write").click();
      await tab.getByTestId("grammar-off").click();
      await tab.getByTestId("spelling-off").click();
      await tab.keyboard.press("Escape");
    },
  },
  "settings-write": {
    open: async (tab) => {
      await tab.getByTestId("appearance").click();
      await tab.getByTestId("settings-group-write").click();
      return tab.getByTestId("settings-sheet");
    },
    close: escape,
  },
  "history-outside": {
    // A typed change, then one from another program: the drawer's History
    // with the disk's row above the writer's.
    open: async (tab) => {
      const editor = tab.locator(".cm-content");
      await editor.click();
      await tab.keyboard.press("Control+Home");
      await tab.keyboard.press("End");
      await tab.keyboard.type(" Revised.");
      await tab.waitForTimeout(2500);
      if (ctx) fs.appendFileSync(path.join(ctx.root, "main.tex"), "Written by another editor.\n");
      await tab.waitForTimeout(2500);
      await showDrawer(tab, "history");
      await tab.getByTestId("version-who").filter({ hasText: "On disk" }).first().waitFor({ timeout: 20_000 });
      return tab.getByTestId("drawer");
    },
    close: async (tab) => { await showDrawer(tab, "files"); },
  },
  "history-audit": {
    // The drawer for one file, the pointer on Download history in its
    // heading, and Keep every version at its foot: "A file's history as
    // an audit trail" on the direction page.
    open: async (tab) => {
      const editor = tab.locator(".cm-content");
      await editor.click();
      await tab.keyboard.press("Control+Home");
      await tab.keyboard.press("End");
      await tab.keyboard.type(" Revised.");
      await tab.waitForTimeout(2500);
      await showDrawer(tab, "history");
      await tab.getByTestId("version").first().waitFor({ timeout: 20_000 });
      await tab.getByTestId("history-export").hover();
      await tab.waitForTimeout(400);
      return tab.getByTestId("drawer");
    },
    close: async (tab) => { await showDrawer(tab, "files"); },
  },
  "file-menu-history": {
    // A file row's menu with Download history after History.
    open: async (tab) => {
      await tab.getByLabel("Actions for main.tex").click({ force: true });
      const menu = tab.getByTestId("file-menu");
      await menu.waitFor();
      await menu.getByRole("button", { name: "Download history" }).hover();
      return menu;
    },
    close: async (tab) => { await tab.keyboard.press("Escape"); },
  },
  /* The drawers, one surface each: the drawer's own element, so the
     heading row and the body are in the picture.  Sections and Search
     are full in the dark run and empty in the light one, as the page
     draws them; the harness cannot empty a project between themes, so
     the light Sections render is compared for its chrome only. */
  "claude-live": {
    // The column mid-turn, as the page draws it: the writer's question, a
    // folded run of tool calls, the agent's turn with a diff chip and a
    // plan, and an open permission card; a selection chip over the
    // composer and "Waiting on your answer" beside the send.
    open: async (tab) => {
      const composer = tab.locator("textarea");
      await composer.click();
      await composer.fill("#script:showcase\nTighten the abstract's first sentence, and add the missing citation in Results.");
      await composer.press("Enter");
      await tab.getByTestId("permission-card").waitFor({ timeout: 20_000 });
      await tab.getByTestId("tool-run").first().getByRole("button").first().click();
      await tab.waitForTimeout(200);
      return tab.getByTestId("chat");
    },
    close: async (tab) => {
      await tab.getByTestId("deny").click();
      await tab.getByText("Done.").waitFor({ timeout: 20_000 });
      await tab.getByTestId("clear-chat").click();
      await tab.getByTestId("clear-confirm").click();
      await tab.getByTestId("permission-card").waitFor({ state: "detached" });
    },
  },
  "composer-working": {
    // The composer's ring while a turn runs, held at the start of its
    // breath so the photograph is the drawing's live column.
    open: async (tab) => {
      const composer = tab.locator("textarea");
      await composer.click();
      await composer.fill("#script:working\nRead the theory chapter, then rebuild.");
      await composer.press("Enter");
      await tab.locator('[data-testid="composer"][data-working="working"]').waitFor({ timeout: 20_000 });
      await tab.getByTestId("composer").evaluate((card) => {
        for (const a of card.getAnimations({ subtree: true })) { a.pause(); a.currentTime = 0; }
      });
      return tab.getByTestId("chat");
    },
  },
  "composer-waiting": {
    // A permission card open: the ring in the warn ink, as the dot is.
    open: async (tab) => {
      const composer = tab.locator("textarea");
      await composer.click();
      await composer.fill("#script:permission\nRun the command.");
      await composer.press("Enter");
      await tab.locator('[data-testid="composer"][data-working="waiting"]').waitFor({ timeout: 20_000 });
      await tab.getByTestId("composer").evaluate((card) => {
        for (const a of card.getAnimations({ subtree: true })) { a.pause(); a.currentTime = 0; }
      });
      return tab.getByTestId("chat");
    },
  },
  "find-vim": {
    // The source pane with find open and the Vim bar under it, as the
    // page's dark strips drawing has them.
    open: async (tab) => {
      // Find first: under Vim, Ctrl-f is a page down.
      await tab.locator(".cm-content").click();
      await tab.keyboard.press("Control+f");
      const panel = tab.locator(".cm-panel.cm-search");
      await panel.waitFor();
      await tab.keyboard.type("citation");
      await tab.keyboard.press("Enter");
      await panel.getByRole("button", { name: "Match case" }).click();
      await tab.getByTestId("appearance").click();
      await tab.getByTestId("settings-group-write").click();
      await tab.getByTestId("keymap-vim").click();
      await tab.keyboard.press("Escape");
      await tab.locator(".cm-vim-panel").waitFor({ timeout: 15_000 });
      await tab.waitForTimeout(200);
      return tab.getByTestId("editor-pane");
    },
    close: async (tab) => {
      await tab.keyboard.press("Escape");
      await tab.getByTestId("appearance").click();
      await tab.getByTestId("keymap-default").click();
      await tab.keyboard.press("Escape");
    },
  },
  "pdf-find": {
    // The preview's find bar over the page field: the same strip the
    // editor's find is.
    open: async (tab) => {
      await tab.locator(".nx-page").first().waitFor({ timeout: 60_000 });
      await tab.locator(".nx-page").first().click();
      await tab.keyboard.press("Control+f");
      await tab.getByTestId("pdf-find-bar").waitFor();
      await tab.getByTestId("pdf-find").fill("section");
      await tab.waitForTimeout(400);
      return tab.getByTestId("preview-pane");
    },
    close: async (tab) => { await tab.getByTestId("pdf-find-close").click(); },
  },
  "claude-welcome": {
    // An empty conversation: the welcome with its three cards, and "/rev"
    // typed so the prompt menu shows over the composer.
    open: async (tab) => {
      const composer = tab.locator("textarea");
      await composer.click();
      await composer.fill("/rev");
      await tab.getByTestId("prompt-menu").waitFor({ timeout: 10_000 }).catch(() => undefined);
      return tab.getByTestId("chat");
    },
    close: async (tab) => {
      await tab.locator("textarea").fill("");
      await tab.locator(".cm-content").click();
    },
  },
  "claude-past": {
    // The filed-away conversations, with the project's cost at the foot.
    open: async (tab) => {
      const composer = tab.locator("textarea");
      for (const question of ["Tighten the abstract's first sentence", "Make the table in Results readable"]) {
        await composer.click();
        await composer.fill(`#script:reply\n${question}`);
        await composer.press("Enter");
        await tab.getByText(/A label attaches a name/).last().waitFor({ timeout: 20_000 });
        await tab.getByTestId("clear-chat").click();
        await tab.getByTestId("clear-confirm").click();
        await tab.getByText(/A label attaches a name/).waitFor({ state: "detached" });
      }
      await tab.getByTestId("past-open").click();
      await tab.getByTestId("past-conversation").first().waitFor({ timeout: 10_000 });
      await tab.getByTestId("past-conversation").first().hover();
      return tab.getByTestId("chat");
    },
    close: async (tab) => { await tab.getByTestId("past-back").click(); },
  },
  "claude-table": {
    // A reply with a narrow table and a six-column one that scrolls.
    open: async (tab) => {
      const composer = tab.locator("textarea");
      await composer.click();
      await composer.fill("#script:table\nPut the three fits side by side.");
      await composer.press("Enter");
      await tab.getByTestId("prose-table").nth(1).waitFor({ timeout: 20_000 });
      return tab.getByTestId("chat");
    },
    close: async (tab) => {
      await tab.getByTestId("clear-chat").click();
      await tab.getByTestId("clear-confirm").click();
    },
  },
  "markdown-table": {
    // The Markdown preview with a table on its paper.
    open: async (tab) => {
      fs.writeFileSync(
        path.join(ctx!.root, "notes.md"),
        "# Notes on the fits\n\nThe three solvents, side by side.\n\n"
          + "| Solvent | ε | τ₁ (fs) | τ₂ (ps) |\n|---|--:|--:|--:|\n"
          + "| Hexane | 1.9 | 182 | 12.4 |\n| Acetonitrile | 37.5 | 176 | 3.1 |\n"
          + "| Water | 80.1 | **158** | 2.1 |\n\nThe lifetimes are in Table 2 of the manuscript.\n",
      );
      await tab.locator('[role="tree"] [data-path="notes.md"]').click();
      await tab.getByTestId("markdown-view").locator("table").waitFor({ timeout: 15_000 });
      return tab.getByTestId("markdown-view");
    },
    close: async (tab) => {
      await tab.getByTestId("preview-strip").getByRole("button", { name: "Close notes.md" }).click();
    },
  },
  "claude-reads": {
    open: async (tab) => {
      await tab.getByTestId("context-open").click();
      await tab.getByTestId("prompt-entry").first().waitFor({ timeout: 10_000 });
      await tab.getByTestId("prompt-entry").first().hover();
      return tab.getByTestId("chat");
    },
    close: async (tab) => { await tab.getByTestId("reads-back").click(); },
  },
  /* The frame: the shell at 1600, and at 1000 where the drawer overlays
     and the name row shrinks to the mark. */
  "frame": {
    open: async (tab) => tab.locator(".nx-shell"),
  },
  "frame-narrow": {
    open: async (tab) => {
      await tab.setViewportSize({ width: 1000, height: 800 });
      await tab.waitForTimeout(400);
      // The drawer overlays under the band at this width, with its foot.
      await tab.getByTestId("bar-files").click();
      await tab.getByTestId("drawer").waitFor();
      await tab.waitForTimeout(200);
      return tab.locator(".nx-shell");
    },
    close: async (tab) => {
      await tab.getByTestId("bar-files").click();
      await tab.setViewportSize({ width: 1600, height: 1000 });
      await tab.waitForTimeout(400);
    },
  },
  /* The name row against the drawer at its narrowest, in a project whose
     name does not fit: the name fades at the column's edge with the
     chevron at the row's end, and, in the second, has glided under the
     pointer until its end is in view.  The harness's own project has a
     short name, so a second one is registered beside it. */
  "frame-min": {
    open: async (tab) => {
      await openLongNamed(tab);
      await dragRail(tab, -400);
      return tab.locator(".nx-shell");
    },
    close: backToHarness,
  },
  "frame-min-hover": {
    open: async (tab) => {
      await openLongNamed(tab);
      await dragRail(tab, -400);
      const well = tab.getByTestId("project-name");
      await well.hover();
      // The glide takes the overflow at 40 px a second, after a quarter
      // of a second; wait for the transform to reach the shift measured.
      await expect
        .poll(
          () =>
            well.evaluate((el) => {
              const want = parseFloat(el.style.getPropertyValue("--nx-name-shift"));
              const m = getComputedStyle(el.querySelector(".nx-name")!).transform;
              const got = m.startsWith("matrix(") ? Number(m.slice(7, -1).split(",")[4]) : 0;
              return Math.abs(got - want) < 0.5;
            }),
          { timeout: 15_000 },
        )
        .toBe(true);
      return tab.locator(".nx-shell");
    },
    close: backToHarness,
  },
  /* The keyboard on the open tab: the guide's ring, inside the block. */
  "tab-focus": {
    open: async (tab) => {
      await tab.getByTestId("report-problem").focus();
      const button = tab.locator('[data-tab][data-path="main.tex"] > button').first();
      for (let presses = 0; presses < 8; presses++) {
        await tab.keyboard.press("Tab");
        if (await button.evaluate((el) => el === document.activeElement)) break;
      }
      await tab.waitForTimeout(200);
      return tab.getByTestId("editor-header");
    },
    close: async (tab) => {
      await tab.locator(".cm-content").click();
    },
  },
  "drawer-people-empty": {
    open: async (tab) => {
      await showDrawer(tab, "people");
      const panel = tab.getByTestId("share-panel");
      await expect(panel).toHaveAttribute("data-state", /private|shared/, { timeout: 10_000 });
      // The other theme's pass left the project shared: leave it first.
      if ((await panel.getAttribute("data-state")) === "shared") {
        await tab.getByTestId("leave-share").click();
        await tab.getByTestId("confirm-leave").click();
      }
      await expect(panel).toHaveAttribute("data-state", "private", { timeout: 10_000 });
      return tab.getByTestId("drawer");
    },
    close: async (tab) => { await showDrawer(tab, "files"); },
  },
  "drawer-people": {
    // Shared, with an invite made from the drawer: the rows and the field.
    open: async (tab) => {
      await showDrawer(tab, "people");
      const panel = tab.getByTestId("share-panel");
      await expect(panel).toHaveAttribute("data-state", /private|shared/, { timeout: 10_000 });
      if ((await panel.getAttribute("data-state")) === "private") {
        await tab.getByTestId("share-start").click();
      } else {
        await tab.getByTestId("make-invite").click();
      }
      await expect(tab.getByTestId("invite-text")).toBeVisible({ timeout: 10_000 });
      return tab.getByTestId("drawer");
    },
    close: async (tab) => { await showDrawer(tab, "files"); },
  },
  "drawer-files-card": {
    // The Files drawer with the card beside an image's row, as the page
    // draws it: a 1200 by 800 plot named as the page names it.
    open: async (tab) => {
      if (ctx) {
        fs.mkdirSync(path.join(ctx.root, "figures"), { recursive: true });
        fs.writeFileSync(path.join(ctx.root, "figures", "decay-fit.png"), pngOf(1200, 800));
      }
      await showDrawer(tab, "files");
      const folder = tab.locator('[role="tree"] [data-path="figures"]');
      await folder.waitFor();
      if ((await folder.getAttribute("aria-expanded")) !== "true") await folder.click();
      const row = tab.locator('[role="tree"] [data-path="figures/decay-fit.png"]');
      await row.waitFor({ timeout: 10_000 });
      // Hovered again until the card has its image: the card arms after
      // 400 ms and the thumbnail is fetched after that, and a hover that
      // lands while the tree is still settling is dropped.
      await expect(async () => {
        await tab.mouse.move(10, 10);
        await row.hover();
        await tab.getByTestId("file-card").locator("img").waitFor({ timeout: 4_000 });
      }).toPass({ timeout: 30_000 });
      return tab.locator(".nx-shell");
    },
    close: async (tab) => {
      await tab.locator('[role="tree"] [data-path="main.tex"]').hover();
    },
  },
  "drawer-sections": {
    open: async (tab) => {
      await showDrawer(tab, "sections");
      await tab.getByTestId("section-row").first().waitFor();
      return tab.getByTestId("drawer");
    },
    close: async (tab) => { await showDrawer(tab, "files"); },
  },
  "limits": {
    // Three limits, one over and one being typed, and a row under the
    // pointer offering Limit, as "Limits that stay in view" draws them.
    open: async (tab) => {
      await tab.route("**/words?*", (route) => {
        const first = Number(new URL(route.request().url()).searchParams.get("first"));
        route.fulfill({ json: { words: first < 40 ? 212 : 1240, scope: "section" } });
      });
      await tab.request.post(`${ctx!.base}/api/projects/${ctx!.id}/settings`, {
        data: { wordLimits: { Abstract: 250, Discussion: 1200 } },
      });
      await showDrawer(tab, "sections");
      await tab.getByTestId("section-limit").first().waitFor();
      const results = tab.locator(".nx-section-row").filter({ hasText: "Results" });
      await results.hover();
      return tab.getByTestId("drawer");
    },
    close: async (tab) => {
      await tab.request.post(`${ctx!.base}/api/projects/${ctx!.id}/settings`, { data: { wordLimits: {} } });
      await showDrawer(tab, "files");
    },
  },
  "bib-repairs": {
    // The four rows a press repairs, the first under the pointer, as "One-
    // click fixes on the .bib rows" draws them.
    open: async (tab) => {
      const bib = [
        "@article{vaswani2017,", "  author = {Vaswani, A},", "  title = {Attention for BERT and NLP},",
        "  journal = {NeurIPS},", "  year = {2017},", "  doi = {10.1/a},", "  url = {https://example.org/a}", "}", "",
        "@article{lee2019,", "  author = {Lee, A},", "  title = {One},", "  journal = {J},", "  year = {2019},", "  doi = {10.2/y}", "}", "",
        "@article{Paper_on_hopping,", "  author = {Tully, John C.},", "  title = {Hopping},", "  journal = {J},", "  year = {1990}", "}", "",
        "@article{lee2019b,", "  author = {Lee, A},", "  title = {One},", "  year = {2019},", "  doi = {10.2/Y}", "}", "",
      ].join("\n");
      await tab.request.put(`${ctx!.base}/api/projects/${ctx!.id}/file`, {
        data: { path: "references.bib", text: bib, compile: false, create: true },
      });
      await tab.locator('[role="tree"] [data-path="references.bib"]').click();
      await showDrawer(tab, "build");
      const drawer = tab.getByTestId("drawer");
      await drawer.getByText(/title has BERT and NLP unprotected/).waitFor({ timeout: 15_000 });
      await drawer.locator("div.group").filter({ hasText: /title has BERT/ }).hover();
      return drawer;
    },
    close: async (tab) => { await showDrawer(tab, "files"); },
  },
  "consistency": {
    // Notes a copy editor would send, as "Consistency checks that need no
    // model" draws them, the first under the pointer.
    open: async (tab) => {
      const text = [
        "\\documentclass{article}", "\\begin{document}",
        "The dataset was cleaned, the dataset split, the dataset kept.",
        "We wrote up the data set. As in Fig.~1, then Fig.~2; as in Figure~3, so.",
        "The colour, the color, the color. We use surface hopping (SH) here.",
        "\\end{document}", "",
      ].join("\n");
      await tab.request.put(`${ctx!.base}/api/projects/${ctx!.id}/file`, {
        data: { path: "notes.tex", text, compile: false, create: true },
      });
      await tab.locator('[role="tree"] [data-path="notes.tex"]').click();
      await showDrawer(tab, "build");
      const drawer = tab.getByTestId("drawer");
      await drawer.getByText(/"data set" here/).waitFor({ timeout: 15_000 });
      await drawer.locator("div.group").filter({ hasText: /"data set" here/ }).hover();
      return drawer;
    },
    close: async (tab) => { await showDrawer(tab, "files"); },
  },
  "figures": {
    // The Sections drawer on Figures, after a build, the second row under
    // the pointer, as "A figures and tables list" draws it.
    open: async (tab) => {
      await showDrawer(tab, "sections");
      await tab.getByTestId("structure-figures").click();
      const rows = tab.getByTestId("figure-row");
      await expect(rows.first()).toContainText(/p\. \d/, { timeout: 60_000 });
      if ((await rows.count()) > 1) await rows.nth(1).hover();
      return tab.getByTestId("drawer");
    },
    close: async (tab) => {
      await tab.getByTestId("structure-sections").click();
      await showDrawer(tab, "files");
    },
  },
  "records": {
    // Before you submit after asking the publishers' records, as
    // "Retraction and published-version check" draws it; the answers are
    // a stand-in, since no render reaches Crossref.
    open: async (tab) => {
      await tab.route("**/submit/records", (route) => {
        if (route.request().method() === "GET") return route.fulfill({ json: { dois: 23 } });
        const row = (kind: string, severity: string, message: string, line: number, title: string) => ({
          kind, severity, message, file: "references.bib", line, page: null, source: "submit",
          explain: { title, detail: "", fix: "" },
        });
        return route.fulfill({ json: { asked: 23, unknown: 2, failed: 0, findings: [
          row("retracted", "error", "wakefield1998 has been retracted", 212, "Retracted"),
          row("published", "warning", "lee2019 is a preprint; its journal version is 10.1364/OE.572415", 40, "Published since"),
        ] } });
      });
      await showDrawer(tab, "submit");
      await tab.getByTestId("submit-check").click();
      await tab.getByTestId("submit-records").click({ timeout: 60_000 });
      await tab.getByTestId("submit-records-said").waitFor();
      return tab.getByTestId("drawer");
    },
    close: async (tab) => { await showDrawer(tab, "files"); },
  },
  "page-count": {
    open: async (tab) => {
      await tab.request.post(`${ctx!.base}/api/projects/${ctx!.id}/settings`, { data: { pageLimit: 1 } });
      await tab.locator("[data-testid='status-strip'] >> text=Rebuild").click({ modifiers: ["Shift"] });
      await tab.getByTestId("page-count").waitFor({ timeout: 60_000 });
      return tab.getByTestId("status-strip");
    },
    close: async (tab) => {
      await tab.request.post(`${ctx!.base}/api/projects/${ctx!.id}/settings`, { data: { pageLimit: 0 } });
    },
  },
  "drawer-search": {
    open: async (tab) => {
      await showDrawer(tab, "search");
      await tab.getByTestId("project-search").fill("section");
      await tab.getByTestId("search-hit").first().waitFor({ timeout: 10_000 });
      await tab.getByTestId("search-hit").nth(1).hover();
      return tab.getByTestId("drawer");
    },
    close: async (tab) => {
      await tab.getByTestId("project-search").fill("");
      await showDrawer(tab, "files");
    },
  },
  "drawer-trash": {
    open: async (tab) => {
      await showDrawer(tab, "files");
      await tab.getByLabel("Actions for appendix.tex").click({ force: true });
      await tab.getByRole("tree").getByRole("button", { name: "Move to trash", exact: true }).click();
      await showDrawer(tab, "trash");
      await tab.getByTestId("trash-entry").first().waitFor({ timeout: 10_000 });
      await tab.getByTestId("trash-entry").first().hover();
      return tab.getByTestId("drawer");
    },
    close: async (tab) => {
      await tab.getByTestId("trash-entry").first().hover();
      await tab.getByRole("button", { name: "Restore" }).first().click();
      await showDrawer(tab, "files");
    },
  },
  "drawer-papers-empty": {
    // Before anything has been searched or read: the field and the one
    // sentence with its action, as the page draws the light drawer.
    // Rendered in a run of its own, since drawer-papers reads a folder
    // and the outcome stays for the rest of the fixture.
    open: async (tab) => {
      // The template's bibliography holds an entry; emptied, so the
      // drawer's sentence is true and it is shown.
      if (ctx) fs.writeFileSync(path.join(ctx.root, "references.bib"), "");
      await showDrawer(tab, "papers");
      await tab.getByTestId("papers-panel").getByRole("button", { name: "Read a folder of PDFs" }).waitFor();
      return tab.getByTestId("drawer");
    },
    close: async (tab) => { await showDrawer(tab, "files"); },
  },
  "drawer-papers": {
    // The search half stubbed, since the harness never reaches a
    // publisher: three rows, the second already added, the first under
    // the pointer with its card; the folder half read for real from two
    // PDFs no DOI can be found in, once, the first time this opens.
    open: async (tab) => {
      if (!scanned && ctx) {
        scanned = true;
        fs.mkdirSync(path.join(ctx.root, "figures"), { recursive: true });
        fs.writeFileSync(path.join(ctx.root, "figures", "scan-2019-03.pdf"), "%PDF-1.4\n% scan");
        fs.writeFileSync(path.join(ctx.root, "figures", "preprint.pdf"), "%PDF-1.4\n% preprint");
        await fetch(`${ctx.base}/api/projects/${ctx.id}/library/scan`, {
          method: "POST",
          headers: { "content-type": "application/json", "x-nexttex-token": ctx.token },
          body: JSON.stringify({ path: path.join(ctx.root, "figures") }),
        });
      }
      await tab.route("**/library/search?*", (route) => route.fulfill({
        status: 200, contentType: "application/json",
        body: JSON.stringify({ source: "crossref", results: [
          { doi: "10.1146/annurev-physchem-052516-050721", title: "Dynamics at conical intersections",
            first: "Schuurman", authors: 2, year: "2018", journal: "Annu. Rev. Phys. Chem.",
            names: ["Michael S. Schuurman", "Albert Stolow"],
            abstract: "Conical intersections are the dominant mechanism for nonadiabatic transitions between electronic states in polyatomic molecules. We review the time-resolved spectroscopies and the ab initio dynamics that together reveal how a wavepacket passes through the seam, and what the passage leaves in the product distribution." },
          { doi: "10.1021/ar970149x", title: "Conical intersections: diabolical and often misunderstood",
            first: "Yarkony", authors: 1, year: "1998", journal: "Acc. Chem. Res.", names: ["David R. Yarkony"], abstract: "" },
          { doi: "10.1063/1.3700152", title: "Ultrafast dynamics through a conical intersection in pyrazine",
            first: "Suzuki", authors: 1, year: "2012", journal: "J. Chem. Phys.", names: ["Toshinori Suzuki"], abstract: "" },
        ] }),
      }));
      await tab.route("**/library/add", (route) => route.fulfill({
        status: 200, contentType: "application/json",
        body: JSON.stringify({ added: true, key: "yarkony1998", title: "Conical intersections", author: "Yarkony", year: "1998" }),
      }));
      await showDrawer(tab, "papers");
      const panel = tab.getByTestId("papers-panel");
      // Hidden until the row is hovered, so waited for as attached.
      await panel.locator("button", { hasText: "Give a DOI" }).nth(1).waitFor({ state: "attached", timeout: 30_000 });
      if ((await panel.getByTestId("papers-result").count()) === 0) {
        await panel.getByTestId("papers-search").fill("conical intersection dynamics");
        await tab.keyboard.press("Enter");
        await panel.getByTestId("papers-result").nth(2).waitFor();
        await panel.getByTestId("papers-result").nth(1).getByTestId("papers-result-add").click();
        await panel.getByTestId("papers-result-added").waitFor();
      }
      await panel.getByTestId("papers-result").first().hover();
      await tab.getByTestId("papers-card").waitFor({ timeout: 5_000 });
      return tab.getByTestId("drawer");
    },
    close: async (tab) => {
      await tab.unroute("**/library/search?*");
      await tab.unroute("**/library/add");
      await showDrawer(tab, "files");
    },
  },
  "drawer-files": {
    // The Files drawer as the page draws it full: the heading's four
    // buttons, the find field with its count, and a row under the pointer.
    open: async (tab) => {
      await showDrawer(tab, "files");
      await tab.getByTestId("file-search-open").click();
      await tab.getByTestId("file-search").fill("fig");
      await tab.waitForTimeout(200);
      const folder = tab.locator('[role="tree"] [data-path="figures"]');
      if (await folder.count()) {
        if ((await folder.getAttribute("aria-expanded")) !== "true") await folder.click();
      }
      const rows = tab.locator('[role="tree"] [role="treeitem"][data-path]');
      await rows.last().hover();
      await tab.waitForTimeout(150);
      return tab.getByTestId("drawer");
    },
    close: async (tab) => {
      await tab.getByTestId("file-search").fill("");
      await tab.getByTestId("file-search-open").click();
    },
  },
  "drawer-git": {
    // A repository with a change, its patch open, as the page's dark
    // drawer has it; the light drawer is the offer.
    open: async (tab) => {
      await showDrawer(tab, "git");
      // The status arrives after the drawer does; wait for either state.
      await tab.locator('[data-testid="git-setup"], .nx-git-status').first().waitFor({ timeout: 20_000 });
      const init = tab.getByTestId("git-init");
      if (await init.count()) {
        await init.click();
        await init.waitFor({ state: "detached", timeout: 20_000 });
        await tab.getByRole("button", { name: "Not now" }).click();
        await tab.locator(".cm-content").click();
        await tab.keyboard.press("Control+End");
        await tab.keyboard.type("\nA sentence the harness inserted.");
        await tab.getByTestId("git-change").first().waitFor({ timeout: 30_000 });
        await tab.getByTestId("git-change").first().getByTestId("git-change-toggle").click();
        await tab.getByTestId("git-patch").waitFor({ timeout: 10_000 });
      }
      return tab.getByTestId("drawer");
    },
    close: async (tab) => { await showDrawer(tab, "files"); },
  },
  "drawer-git-history": {
    // Clean, with three commits and the caret on a line the second made:
    // the page's History and "The line you are on".
    open: async (tab) => {
      await showDrawer(tab, "git");
      await tab.locator('[data-testid="git-setup"], .nx-git-status').first().waitFor({ timeout: 20_000 });
      const init = tab.getByTestId("git-init");
      if (await init.count()) {
        await init.click();
        await init.waitFor({ state: "detached", timeout: 20_000 });
        await tab.getByRole("button", { name: "Not now" }).click();
      }
      for (const [line, subject] of [
        ["Add the water data to Figure 2.", "Add the water data to Figure 2"],
        ["Tighten the results section.", "Tighten the results section"],
      ]) {
        await tab.locator(".cm-content").click();
        await tab.keyboard.press("Control+End");
        await tab.keyboard.type(`\n${line}`);
        await tab.getByPlaceholder("What changed").waitFor({ timeout: 30_000 });
        await tab.getByPlaceholder("What changed").fill(subject);
        await tab.getByPlaceholder("What changed").press("Enter");
        await tab.getByText(subject).first().waitFor({ timeout: 20_000 });
      }
      await tab.getByTestId("git-line").filter({ hasText: "Tighten" }).waitFor({ timeout: 20_000 });
      return tab.getByTestId("drawer");
    },
    close: async (tab) => { await showDrawer(tab, "files"); },
  },
  "drawer-git-offer": {
    // Before a repository exists: rendered in a run of its own, since
    // drawer-git makes one.
    open: async (tab) => {
      await showDrawer(tab, "git");
      await tab.getByTestId("git-setup").waitFor({ timeout: 20_000 });
      return tab.getByTestId("drawer");
    },
    close: async (tab) => { await showDrawer(tab, "files"); },
  },
  "drawer-submit": {
    open: async (tab) => {
      await showDrawer(tab, "submit");
      await tab.getByTestId("submit-check").click();
      await tab.getByTestId("submit-row").first().waitFor({ timeout: 60_000 });
      await tab.getByTestId("submit-row").first().click();
      await tab.waitForTimeout(300);
      return tab.getByTestId("drawer");
    },
    close: async (tab) => { await showDrawer(tab, "files"); },
  },
  "drawer-submit-more": {
    // The three kinds the fifth run added: a figure with no alt text, the
    // PDF's own title and author, and PDF/A once the venue is said to want
    // it.  The figure is typed, since the sources are read as they are.
    open: async (tab) => {
      await typeLine(tab, "\\includegraphics[width=3in]{figures/decay-fit}");
      if (ctx) {
        await fetch(`${ctx.base}/api/projects/${ctx.id}/settings`, {
          method: "POST",
          headers: { "content-type": "application/json", "x-nexttex-token": ctx.token },
          body: JSON.stringify({ pdfa: true }),
        });
      }
      await showDrawer(tab, "submit");
      await tab.getByTestId("submit-check").click();
      await tab.locator('[data-testid="submit-row"][data-kind="pdfa"]').waitFor({ timeout: 60_000 });
      await tab.waitForTimeout(300);
      return tab.getByTestId("drawer");
    },
    close: async (tab) => {
      if (ctx) {
        await fetch(`${ctx.base}/api/projects/${ctx.id}/settings`, {
          method: "POST",
          headers: { "content-type": "application/json", "x-nexttex-token": ctx.token },
          body: JSON.stringify({ pdfa: false }),
        });
      }
      await showDrawer(tab, "files");
    },
  },
  workspace: {
    // The shell at rest, at the page's width: the rail, the two panes and
    // the column, with nothing open.
    open: async (tab) => tab.locator(".nx-shell"),
  },
  strips: {
    // The three folded strips at once: Source, Preview and Claude, as the
    // page draws them side by side.  The shell is the photograph, so the
    // strips are seen against the row they sit in.
    open: async (tab) => {
      // The folds are remembered across the reload between themes, so a
      // pane may already be a strip when this runs.
      const fold = async (label: string, strip: string) => {
        if (await tab.getByTestId(strip).count()) return;
        await tab.getByRole("button", { name: label }).click();
        await tab.getByTestId(strip).waitFor();
      };
      await fold("Fold this panel away", "collapsed-claude");
      await fold("Fold the source away", "collapsed-source");
      await fold("Fold the preview away", "collapsed-preview");
      await tab.waitForTimeout(200);
      return tab.locator(".nx-shell");
    },
    close: async (tab) => {
      // Unfolded by their strips rather than by a reload: the folds are
      // remembered, so a reload would come back folded.
      for (const strip of ["collapsed-source", "collapsed-preview", "collapsed-claude"]) {
        await tab.getByTestId(strip).click().catch(() => undefined);
        await tab.waitForTimeout(150);
      }
      await tab.locator(".cm-editor").waitFor({ timeout: 30_000 });
    },
  },
  pill: {
    // Only on the parked overlay, so the window narrows first.
    open: async (tab) => {
      await tab.setViewportSize({ width: 1200, height: 1000 });
      await tab.waitForTimeout(300);
      return tab.getByTestId("agent-button-claude");
    },
    close: async (tab) => {
      await tab.setViewportSize({ width: 1600, height: 1000 });
      await tab.waitForTimeout(300);
    },
  },
  notices: {
    // A real notice rather than one forced through the store, which a
    // production build does not expose: an upload of a file the build
    // would run is refused and said.
    open: async (tab) => {
      await showDrawer(tab, "files");
      await tab.getByTestId("upload").click();
      await tab.locator("#nx-upload").setInputFiles({
        name: "latexmkrc", mimeType: "text/plain", buffer: Buffer.from("$pdf_mode = 1;\n"),
      });
      const chooser = tab.getByTestId("upload-staging");
      await chooser.getByRole("button", { name: "Upload", exact: true }).click();
      await tab.getByTestId("notices").getByText(/refused/).waitFor();
      return tab.getByTestId("notices");
    },
  },
  // The Claude session, drawn on the direction page's "The Claude
  // session" (23 October 2026).
  "session-live": {
    open: async (tab) => {
      const composer = tab.locator("textarea");
      await composer.click();
      await composer.fill("#script:session\nPut the three fits side by side.");
      await composer.press("Enter");
      await tab.getByTestId("compacted").filter({ hasText: "to 14" }).waitFor({ timeout: 20_000 });
      return tab.getByTestId("chat");
    },
  },
  "session-refused": {
    open: async (tab) => {
      const composer = tab.locator("textarea");
      await composer.click();
      await composer.fill("#script:session-remote\nTighten the abstract.");
      await composer.press("Enter");
      await tab.getByTestId("refused").waitFor({ timeout: 20_000 });
      return tab.getByTestId("chat");
    },
  },
  "session-high": {
    open: async (tab) => {
      await tab.getByTestId("model-open").click();
      await tab.getByTestId("mode-project").click();
      const composer = tab.locator("textarea");
      await composer.click();
      await composer.fill("#script:session-high\nList every place hexane is named.");
      await composer.press("Enter");
      await tab.getByTestId("foot-context").filter({ hasText: "54" }).waitFor({ timeout: 20_000 });
      return tab.getByTestId("chat");
    },
    close: async (tab) => {
      await tab.getByTestId("auto-chip").click();
    },
  },
  "session-view-on": {
    open: async (tab) => {
      const composer = tab.locator("textarea");
      await composer.click();
      await composer.fill("#script:session\nPut the three fits side by side.");
      await composer.press("Enter");
      await tab.getByTestId("compacted").filter({ hasText: "to 14" }).waitFor({ timeout: 20_000 });
      await tab.getByTestId("session-open").click();
      await tab.getByTestId("session-remote").click();
      await tab.getByTestId("session-remote-state").filter({ hasText: "Connected" }).waitFor();
      return tab.getByTestId("chat");
    },
    close: async (tab) => {
      await tab.getByTestId("session-remote").click();
    },
  },
  "session-view-off": {
    open: async (tab) => {
      const composer = tab.locator("textarea");
      await composer.click();
      await composer.fill("#script:session-high\nList every place hexane is named.");
      await composer.press("Enter");
      await tab.getByTestId("foot-context").filter({ hasText: "54" }).waitFor({ timeout: 20_000 });
      await tab.getByTestId("session-open").click();
      await tab.getByTestId("session-name").fill("thesis-ch3");
      return tab.getByTestId("chat");
    },
  },
  "settings-remote": {
    open: async (tab) => {
      await tab.getByTestId("appearance").click();
      await tab.getByTestId("settings-group-project").click();
      await tab.getByTestId("settings-remote").waitFor();
      return tab.getByTestId("settings-sheet");
    },
  },
  "settings-compact": {
    open: async (tab) => {
      await tab.getByTestId("appearance").click();
      await tab.getByTestId("settings-group-install").click();
      await tab.getByTestId("settings-compact").waitFor();
      return tab.getByTestId("settings-sheet");
    },
  },
  // A citation opens its paper (27 October 2026): the card with a PDF
  // found three folders deep, the pointer on Open PDF; and an entry of the
  // typeset bibliography under the pointer.
  "cite-paper": {
    open: async (tab) => {
      const folder = path.join(ctx.root, "literature", "dynamics", "2008");
      fs.mkdirSync(folder, { recursive: true });
      fs.writeFileSync(path.join(folder, "knuth1984.pdf"), "%PDF-1.4\n%%EOF\n");
      await tab.locator(".cm-content").click();
      await tab.keyboard.press("Control+End");
      await tab.keyboard.type("\nAs in \\cite{knuth1984}.");
      const tip = tab.locator(".nx-link-tooltip");
      await expect.poll(async () => {
        await tab.mouse.move(5, 5);
        await tab.waitForTimeout(150);
        const word = tab.locator(".cm-line", { hasText: "As in" }).last();
        const box = await word.boundingBox();
        if (!box) return 0;
        await tab.mouse.move(box.x + 90, box.y + box.height / 2);
        await tab.mouse.move(box.x + 91, box.y + box.height / 2);
        await tip.waitFor({ timeout: 3_000 }).catch(() => undefined);
        await tab.waitForTimeout(300);
        return tab.getByTestId("link-paper").count();
      }, { timeout: 45_000, intervals: [700] }).toBeGreaterThan(0);
      await tab.getByTestId("link-paper").hover();
      return tip;
    },
  },
  "bib-paper": {
    open: async (tab) => {
      // Into both documents: the harness previews a second one, and
      // whichever the strip shows then has the bibliography.
      // biblatex, as the template is, so its `.bbl` is the one on disk.
      const bibDoc = String.raw`\documentclass{article}
\usepackage[backend=biber, style=numeric, sorting=none]{biblatex}
\addbibresource{references.bib}
\usepackage{hyperref}
\begin{document}
Knuth wrote one book~\cite{knuth1984}, Tully a paper~\cite{tully1990}.
\printbibliography
\end{document}
`;
      for (const name of ["main.tex", "supplement.tex"]) fs.writeFileSync(path.join(ctx.root, name), bibDoc);
      fs.appendFileSync(path.join(ctx.root, "references.bib"),
        "\n@article{tully1990,\n  author = {Tully, John C.},\n  title = {Molecular dynamics with electronic transitions},\n  doi = {10.1063/1.459170},\n  year = {1990},\n}\n");
      fs.mkdirSync(path.join(ctx.root, "papers"), { recursive: true });
      fs.writeFileSync(path.join(ctx.root, "papers", "knuth1984.pdf"), "%PDF-1.4\n%%EOF\n");
      const entry = tab.locator('.nx-page-link[data-paper="knuth1984"]');
      await entry.waitFor({ state: "attached", timeout: 60_000 });
      await expect.poll(async () => {
        await tab.mouse.move(5, 5);
        await entry.hover();
        return entry.getAttribute("data-open");
      }, { timeout: 20_000 }).toBe("");
      return tab.locator(".nx-page").first();
    },
  },
};

async function dress(tab: Page, theme: string) {
  await tab.setViewportSize({ width: 1600, height: 1000 });
  await tab.evaluate((t) => window.localStorage.setItem("nexttex.theme", t), theme);
  await tab.reload();
  await tab.locator(".cm-editor").waitFor({ timeout: 30_000 });
  await tab.waitForTimeout(800);
}

/* One test per surface and theme, each with a server and a project of its
 * own (the fixtures'). The harness used to render every surface in one
 * test on one project, catching each failure as a note: earlier surfaces
 * edited the project, so by the Sections drawer main.tex had no section
 * to list, and 13 of 98 surfaces wrote a failure note while the run said
 * "1 passed" (Q-056). Now a surface that cannot be reached fails its test,
 * and each starts from the fixture as it is. */
const NAMES = WANTED.length ? WANTED : Object.keys(SURFACES);
for (const theme of THEMES) {
  for (const name of NAMES) {
    test(`${name}, ${theme}`, async ({ app, project, tab }) => {
      test.setTimeout(180_000);
      const surface = SURFACES[name];
      if (!surface) throw new Error(`no surface called ${name}`);
      fs.mkdirSync(OUT, { recursive: true });
      // A second document, so the preview strip is a strip with a "+" and
      // the download menu has two rows, as on the page. The second is
      // previewed, so the strip has two tabs; the third is not, so the
      // "+" has something to offer.
      for (const extra of ["supplement.tex", "appendix.tex"]) {
        fs.writeFileSync(
          path.join(project.root, extra),
          "\\documentclass{article}\n\\begin{document}\nSupplementary information.\n\\end{document}\n",
        );
      }
      await fetch(`${app.base}/api/projects/${project.id}/previews`, {
        method: "POST",
        headers: { "content-type": "application/json", "x-nexttex-token": app.token },
        body: JSON.stringify({ path: "supplement.tex" }),
      });
      ctx = { base: app.base, token: app.token, id: project.id, root: project.root };
      scanned = false;
      await dress(tab, theme);
      tab.setDefaultTimeout(15_000);
      const target = await surface.open(tab);
      await target.waitFor({ timeout: 15_000 });
      await tab.waitForTimeout(250);
      await target.screenshot({ path: path.join(OUT, `${name}--${theme}.png`) });
    });
  }
}
