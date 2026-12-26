# ADR-0026: A Raspberry Pi shows the family panes, outside the compositor

**Status:** Accepted (2026-12-26; #179). Amends
[ADR-0010](0010-roku-is-the-client-platform.md) (Roku is still the platform for
the wall, and one screen is not a Roku),
[ADR-0005](0005-product-runtime-split-with-kalmia.md) (this client's own server
and play live here) and
[ADR-0020](0020-only-the-rubric-and-the-remote-change-the-wall.md) (its rule
covers the wall, and this screen is not the wall).

## Context

Since late November a Raspberry Pi in the house has shown the `family-today`
and `family-week` panes in turn. It was built as a mode of an unrelated private
project's kiosk, because that project had the only working kiosk playbook. So a
screen that shows nothing but this repo's panes was changed and deployed from a
repo that has nothing to do with it, and ADR-0010's "every screen is a Roku"
was not true.

kalmia now has the kiosk as a role of its own
([kalmia ADR-0008](https://github.com/lentago/kalmia/blob/main/docs/adr/0008-pi-cards-and-kiosk-base.md)),
which leaves only the page, its server and a short play to own.

## Decision

- **The family screen is a brasenia client and lives in `family-screen/`**: its
  page, its local server and its play. That is an exception to ADR-0005, which
  puts every unit in kalmia. It is a narrow one: the server exists only to serve
  this page and changes when the page does, and kalmia's own rule is that a
  kiosk's page and server stay with the product. The kiosk under it stays in
  kalmia, pinned to a commit, and none of its scripts are copied here. LXC 118's
  runtime is unaffected.
- **It reads the bus and never the pointer.** It shows two named panes, and the
  compositor's choice does not reach it. So "the compositor is the only writer
  to the screen" now means the wall: this screen takes nothing from the wall and
  gives it nothing.
- **It turns between two panes on a timer.** ADR-0020 ended that on the wall,
  where a change should mean something happened. This screen has one subject, and
  a person standing at it can wait 30 seconds.
- **It holds no credential for the bus**, as with LXC 118. It reads pub over the
  LAN.

## Alternatives

- **A Roku with its own stream.** ADR-0010 left this open. It costs about 1.4
  cores of 4K encoding, all day, to show two pages that change a few times a
  day.
- **Show the wall's choice here too.** Then nobody could count on finding the
  family's day on it, which is what it is for.
- **Its own repo.** It is three small files of page and one play, and they
  change when the panes do.

## Consequences

- A change to the panes' size or palette now has a second reader in the same
  repo: `family-screen/page/` assumes 1920×1080 and the panes' background.
- Nothing applies on merge. Somebody runs `family-screen/deploy.sh`, and the
  read-only root makes that a reboot before and after.
- The homework touch screen (#156), if it is built, has a pattern to follow. It
  would need touch and sound, which the base does not cover yet.
