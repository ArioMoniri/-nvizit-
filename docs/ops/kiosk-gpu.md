# Kiosk acceptance: hardware compositing for the orb

The booth's orb (owner decision 156: the welcome orb that resolves into Viva, the orb wipe between the
onboarding pages, the halo behind their cards) moves only with `transform`, `opacity` and SVG attributes.
On a GPU these are a few textured layers a frame. Without one, Chrome blends every layer on the CPU and the
orb cannot keep 60 fps: measured on a machine with no GPU, a 400 px orb ran at 10 fps and the intro at 11.

The booth protects itself: the **frame guard** samples the first second after the page has loaded and,
when the 95th percentile frame time is over **20 ms**, shows the still version for the rest of the visit
(a still orb and 120 ms cross-fades, the same as `prefers-reduced-motion`). `<html data-orb-motion="still">`
says it happened. So a slow kiosk is safe, but it never shows the designed motion. Check each kiosk once.

## The check, on the kiosk itself

1. Open `chrome://gpu` in the kiosk's Chrome (outside kiosk mode, the same Chrome and the same flags).
   Under *Graphics Feature Status* the kiosk passes only if it reads:
   - **Compositing: Hardware accelerated**
   - **Canvas: Hardware accelerated**
   - **Rasterization: Hardware accelerated** (or *Hardware accelerated on all pages*)

   *Software only*, *Disabled* or a GPU process that crashed (*Problems Detected*) fails it.
2. Open the booth, let the welcome play, then open DevTools → Console and type
   `document.documentElement.dataset.orbMotion`. It must be `"full"`. `"still"` means the guard found the
   screen too slow: the kiosk fails, whatever `chrome://gpu` said.
3. Optional, for the numbers: DevTools → Performance, record the welcome and the T.C. → appointment
   transition. p95 frame time must be **≤ 20 ms**.

## When it fails

- Do not start Chrome with `--disable-gpu`, `--disable-gpu-compositing` or `--use-gl=swiftshader`. Remove
  them from the kiosk shortcut or policy (`docs/handoff/kiosk-access.md` lists the flags the booth needs).
- A blocklisted GPU or driver (`chrome://gpu` → *Driver Bug Workarounds*, *Problems Detected*): update the
  graphics driver. `--ignore-gpu-blocklist` is a last resort, to be tried by hand and kept only if the
  booth then runs for a day without a GPU-process crash.
- Remote desktop and some virtual machines give Chrome no GPU: run the kiosk on the device itself.
- Nothing else is needed: the still version is the designed fallback and the booth stays fully usable.
