import { useState } from "react";
import { useStore } from "../store";
import { Button } from "../ui/Button";
import { Field } from "../ui/controls";
import { isAddress, mailtoFor, type MailInvite } from "../mail-invite";

/** "Email it": an address, and a button that opens a draft of the invite
 *  in the writer's own mail app. ResearchTex sends nothing itself, so
 *  there is no mail password to keep, and nothing leaves until the writer
 *  presses Send there (`mail-invite.ts`). */
export default function EmailInvite({ kind, invite, testid, project: named }: {
  kind: MailInvite["kind"];
  invite: string;
  testid: string;
  /** The project's name when it is not the one open, as on the sheet the
   *  projects screen opens on a row. */
  project?: string;
}) {
  const open_ = useStore((s) => s.projectName);
  const project = named ?? open_;
  const [to, setTo] = useState("");
  const [opened, setOpened] = useState(false);
  const ready = isAddress(to);
  const open = () => {
    const url = mailtoFor(to, { kind, invite, project });
    if (!url) return;
    window.location.href = url;
    setOpened(true);
  };
  return (
    <div className="px-2 pt-1" data-testid={testid}>
      <Field
        type="email"
        value={to}
        placeholder="Their email address"
        aria-label="The address to email this invite to"
        data-testid={`${testid}-to`}
        frameClassName="w-full"
        onChange={(event) => {
          setTo(event.currentTarget.value);
          setOpened(false);
        }}
        onKeyDown={(event) => {
          if (event.key === "Enter" && ready) open();
        }}
        trailing={
          <Button
            size="inline"
            className="shrink-0"
            data-testid={`${testid}-open`}
            disabled={!ready}
            onClick={open}
          >
            Email it
          </Button>
        }
      />
      <p className="nx-note !px-0" data-testid={`${testid}-note`}>
        {opened
          ? "The draft is in your mail app. Nothing is sent until you send it there."
          : "Opens a draft in your own mail app, addressed and written. Nothing is sent until you send it."}
      </p>
    </div>
  );
}
