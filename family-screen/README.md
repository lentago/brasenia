# The family screen

**What this is:** a Raspberry Pi on a monitor that takes turns between two of
this repo's panes, `family-today` and `family-week`, every 30 seconds. It is a
client of the viewport bus beside the Rokus, and the only one that ignores the
compositor: it always shows the family panes, whatever the wall is showing
([ADR-0026](../docs/adr/0026-a-pi-shows-the-family-panes.md)).

| File | What it is |
|---|---|
| `page/` | The page: one 1920×1080 stage, two sandboxed frames, a clock |
| `family-screen.Caddyfile`, `.service` | The Pi's own web server. It serves the page and passes `/viewport/` through to pub |
| `family-screen.yml`, `inventory.yml` | The Ansible play and the Pi's address |
| `deploy.sh`, `kalmia.pin` | Runs the play with [kalmia's `pi_kiosk` role](https://github.com/lentago/kalmia/blob/main/docs/pi-kiosk.md), at one pinned commit |

## What it shows when something is wrong

- **A pane that answers 404** was taken down by its producer because the brief
  is stale. It leaves the rotation at once.
- **A pane that can't be fetched** keeps its last good copy for its manifest's
  `ttl_minutes` (30 if it names none), then leaves.
- **With neither pane** the screen says "No family brief right now". It never
  shows a browser error, because the page comes from the Pi itself.
- **The clock** runs from the Pi and never needs the network.

A pane is shown with `srcdoc` in a frame with an empty `sandbox`, so nothing in
it can run script. The Pi holds no credential for anything on the bus.

## Set one up

1. Write Raspberry Pi OS with Raspberry Pi Imager: hostname `family-screen`, a
   user with your SSH key, and the house wifi. Boot it once.
2. Put its address in `inventory.yml`, then:

   ```bash
   family-screen/deploy.sh -u <user>
   ssh <user>@<address> sudo reboot
   ```

The root is read-only after that. To change anything, turn that off first:

```bash
ssh <user>@<address> 'sudo raspi-config nonint disable_overlayfs && sudo reboot'
family-screen/deploy.sh -u <user>
ssh <user>@<address> sudo reboot
```

`deploy.sh --card <base image> <name>` builds a card image instead, from a
captured one. Images hold the wifi password and SSH keys: never put one on a
share or in this repo.

## Move to a newer kalmia

Try it with `KALMIA_DIR=~/repos/lentago/kalmia family-screen/deploy.sh …`, look
at the screen, then put the commit in `kalmia.pin`. Nothing on the Pi changes
until somebody runs `deploy.sh`.
