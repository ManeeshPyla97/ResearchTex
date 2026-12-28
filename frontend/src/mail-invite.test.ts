import { describe, expect, test } from "vitest";
import { bodyOf, isAddress, mailtoFor, onlyHere, subjectOf } from "./mail-invite";

const guest = { kind: "guest" as const, invite: "https://paper.example.org/guest/abc", project: "Thesis" };
const install = { kind: "install" as const, invite: "nexttexinviteXYZ", project: "Thesis" };

describe("an invite as an email", () => {
  test("a guest link says to open it in a browser", () => {
    expect(subjectOf(guest)).toBe("Edit Thesis with me in your browser");
    expect(bodyOf(guest)).toContain("Open this link in your browser");
    expect(bodyOf(guest)).toContain(guest.invite);
  });

  test("an install invite says where to paste it", () => {
    expect(subjectOf(install)).toBe("Join Thesis in ResearchTex");
    expect(bodyOf(install)).toContain("Join a shared project");
    expect(bodyOf(install)).toContain(install.invite);
  });

  test("a project with no name is still a sentence", () => {
    expect(subjectOf({ ...guest, project: " " })).toBe("Edit a paper with me in your browser");
  });

  test("the draft is addressed to the one person typed", () => {
    const url = mailtoFor("  dana@uni.edu ", guest);
    expect(url.startsWith("mailto:dana@uni.edu?subject=")).toBe(true);
    const query = new URLSearchParams(url.split("?")[1]);
    expect(query.get("subject")).toBe(subjectOf(guest));
    expect(query.get("body")).toBe(bodyOf(guest));
  });

  test("nothing in the invite can add a recipient or a header", () => {
    const sly = { ...guest, project: "x&cc=eve@evil.test&bcc=eve@evil.test" };
    const url = mailtoFor("dana@uni.edu", sly);
    const query = new URLSearchParams(url.split("?")[1]);
    expect([...query.keys()]).toEqual(["subject", "body"]);
  });

  test("what is not one address gets no draft", () => {
    for (const typed of ["", "dana", "dana@uni", "a@b.c, eve@evil.test", "dana@uni.edu?cc=eve@evil.test", "<dana@uni.edu>"]) {
      expect(isAddress(typed), typed).toBe(false);
      expect(mailtoFor(typed, guest), typed).toBe("");
    }
  });
});

describe("a link only this machine can open", () => {
  test("is one made at localhost", () => {
    expect(onlyHere("http://127.0.0.1:8450/guest/abc")).toBe(true);
    expect(onlyHere("http://localhost:8450/guest/abc")).toBe(true);
    expect(onlyHere("http://macbook.local:8450/guest/abc")).toBe(true);
    expect(onlyHere("https://paper.example.org/guest/abc")).toBe(false);
    expect(onlyHere("not a url")).toBe(false);
  });
});
