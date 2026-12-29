/** Tailscale's own page for allowing Funnel on a machine, which the server
 *  passes on from tailscale's output, is the one link the Public address
 *  setting shows; anything else in that output is left as text. Checked
 *  here as well as on the server, since this is where it becomes a link. */
export function isTailscalePage(link: string): boolean {
  return /^https:\/\/login\.tailscale\.com\/f\/[A-Za-z0-9_-]+\?[A-Za-z0-9_=&.-]+$/.test(link);
}
