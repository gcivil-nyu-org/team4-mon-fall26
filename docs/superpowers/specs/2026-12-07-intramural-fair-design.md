# Intramural Fair page design

## Goal

Give students a public, phone-friendly page that explains which sports are
accepting free-agent requests and how to join. A printed QR code must point to
the same page on the host serving it.

## Page and access

- Add public `core:fair` at `/fair/` so a visitor can scan the QR code before
  signing in.
- Add a link to the fair from the public Home page and the Free agent pool.
- Keep sign-up in the existing `teams:free_agent_pool` flow. It remains
  login-protected; its season query parameter preselects the season after
  login.

## Data

- List seasons selected by `Season.objects.allowing(REQUEST_FREE_AGENT)`, which
  excludes draft and closed seasons and keeps open and active seasons.
- Group seasons under their sport; list seasons without a sport under
  "All-sport leagues".
- Show the registration close date when set. For active seasons, explain that
  free-agent placement is still open even when the registration date has
  passed. Never describe a closed or draft season as accepting requests.
- A sport with no eligible season remains visible with an empty-state line, so
  the list really shows the sports offered at the fair.

## QR code

- Add the `qrcode` Python dependency and use its SVG path factory to generate
  the QR code in memory for `request.build_absolute_uri(reverse("core:fair"))`.
- Pass the encoded SVG to the template as a `data:image/svg+xml;base64,...`
  image source. This avoids external QR services and avoids marking raw SVG as
  trusted HTML.
- Give the image alt text that names its destination. Keep the fair URL visible
  as a normal link for visitors who cannot scan it.

## Layout

- Page header, then sports in `col-lg-8` and the QR card in `col-lg-4`.
- One sport section per sport, each with open seasons, close-date text and a
  season-specific "Join the free-agent pool" link.
- Use the existing Match / Free agents page patterns in `docs/DESIGN.md`:
  cards, Tabler icons, visible labels, no new primary action per season, and
  stacked columns on mobile.

## Tests

- Anonymous visitor gets the page; sign-in is not required to read the fair.
- Open and active seasons appear; draft and closed seasons do not.
- Sport grouping, seasons with no close date, and the no-eligible-season state
  render correctly.
- Each CTA links to the existing free-agent route with that season selected;
  an anonymous click goes through the existing login redirect.
- QR payload encodes the current host's fair URL, and SVG data is embedded
  without an external request.
