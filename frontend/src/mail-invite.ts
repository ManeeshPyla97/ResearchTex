/** An invite, written as an email in the writer's own mail app.
 *
 *  ResearchTex sends no mail. It has no account to send from, and keeping a
 *  mail password in the install's settings would be one more secret on a
 *  machine whose whole story is that nothing leaves it unasked. So "invite
 *  by email" builds a `mailto:` address: the writer's own mail app opens
 *  with the address, the subject and the invite already in place, and
 *  nothing goes anywhere until they press Send there.
 *
 *  Two kinds of invite. A guest link opens in a browser, so the mail says
 *  to open it. An invite between installs is pasted into the other
 *  person's ResearchTex, so the mail says where.
 */

export type MailInvite = {
  kind: "guest" | "install";
  /** The guest link's address, or the install invite's text. */
  invite: string;
  /** The project's name, for the subject. Empty is "a paper". */
  project: string;
};

/** One address, as a person types one. Deliberately plain: an address
 *  this refuses can still be typed into the mail app itself. */
const ADDRESS = /^[^\s@,;<>()"]+@[^\s@,;<>()"]+\.[^\s@,;<>()".]+$/;

export function isAddress(text: string): boolean {
  return ADDRESS.test(text.trim());
}

export function subjectOf(invite: MailInvite): string {
  const name = invite.project.trim() || "a paper";
  return invite.kind === "guest"
    ? `Edit ${name} with me in your browser`
    : `Join ${name} in ResearchTex`;
}

export function bodyOf(invite: MailInvite): string {
  const name = invite.project.trim() || "the paper";
  if (invite.kind === "guest") {
    return [
      `I'd like you to edit ${name} with me. Open this link in your browser, type your name, and you're in:`,
      "",
      invite.invite,
      "",
      "There's nothing to install and no account to make. The link is for you, so please don't pass it on.",
    ].join("\n");
  }
  return [
    `I'd like you to work on ${name} with me in ResearchTex. In ResearchTex, choose Add, then Join a shared project, and paste this invite:`,
    "",
    invite.invite,
    "",
    "It works once and expires in a week, so please don't pass it on.",
  ].join("\n");
}

/** The `mailto:` address that opens the draft, or "" for an address that
 *  is not one. Every part is percent-encoded, so an invite or a name
 *  cannot add a recipient, a copy or a header of its own. */
export function mailtoFor(to: string, invite: MailInvite): string {
  const address = to.trim();
  if (!isAddress(address)) return "";
  const query = `subject=${encodeURIComponent(subjectOf(invite))}&body=${encodeURIComponent(bodyOf(invite))}`;
  return `mailto:${encodeURIComponent(address).replace(/%40/g, "@")}?${query}`;
}

/** Whether a guest link's address can only be opened on this machine,
 *  which is what a link made on an install reached at localhost is. */
export function onlyHere(url: string): boolean {
  try {
    const host = new URL(url).hostname;
    return host === "localhost" || host === "::1" || host === "[::1]"
      || host.startsWith("127.") || host.endsWith(".local") || host === "0.0.0.0";
  } catch {
    return false;
  }
}
