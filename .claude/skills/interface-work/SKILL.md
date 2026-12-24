---
name: interface-work
description: How a change to what a ResearchTex writer sees is designed, built and shown. Read before touching frontend/src components, styles, copy or layout.
---

`docs/style-guide.md` decides the look: the tokens, the type roles, the kit
in `frontend/src/ui/` as the only source of controls, and the copy rules. A
literal colour, size or raw control in a component is a defect. A change
that needs something the guide does not have adds it to the guide in the
same commit.

The design decisions are yours to make from the guide. They wait for the
owner only when the owner asked to see a preview first.

1. **Draw it first only when it is new.** A new screen, panel or pattern is
   drawn on the direction page, the Artifact at
   https://claude.ai/artifact/9dczkpMaP23Be5H5AEJVPp, in the page's own idiom
   and in both themes. Republish it at that address and never replace it;
   its index names every section, and a proposal that loses is taken off
   while the winner stays with a line under Decided. A change to something
   that exists skips this step.
2. **Build it** from the kit.
3. **Prove it**: a Playwright spec in `e2e/specs/`, the surface registered in
   the sweeps the guide names, and its file in an area of `e2e/areas.json`.
4. **Look at it.** Render the running app in both themes, before and after,
   and compare with the drawing if there is one. Fix what differs. Put the
   before and after pictures in your reply to the owner.
5. **Write it down** in the section of `docs/design.md` it changes, found by
   searching, and in `README.md` if a writer would act on it.
