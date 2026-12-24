# PCB Verify as a product: draft

Status: **parked on December 23, 2026.** The owner wants the app trained to assess boards first, and this picked up afterwards. Nothing here is built yet.

## What the owner asked for (December 23, 2026)

- An account that stores your design reviews. 7 boards are free. After that you delete boards you don't need, or pay to store up to 15.
- A home page: what the app can do, how it is trained, and how reliable it is, with figures such as boards tested and user satisfaction.
- Signed in: a page with your saved verifications, and a way to start a new one.
- A settings page: manufacturer defaults and whatever else is useful.
- Minimal, to save computing power, but it must look high quality and purposeful, not cheap or tacky.
- Ask about gaps.

## Facts that shape it

- There is no language model in the app. It uses fixed rules and physics, and "training" means testing it on boards with known faults. The home page has to say that.
- Every figure on the home page must be real and come from saved results. There are no users yet, so there is no satisfaction figure to show.
- Told the supply currents, the app catches 13 of 15 planted faults; without them it catches 0 of 15 (20 trial cases, dropped-track fix included). Today's app has no place to enter them, so the new one needs a step for it.
- Today everything runs on the user's computer and the start page promises that files stay there. Accounts change that promise unless only results are stored.
- Three layouts for the check screen were drawn: A problems first, B board first, C guided steps. The owner has not chosen. A and B were then drawn as a clickable page with a real board (scratchpad `ui/layouts.py`). The power step of C goes into either.
- The start of a check runs in processes of its own, so whatever starts the app needs the `__main__` guard. Without it the check never ends.
- In today's app some copper areas are drawn with wrong triangles; the drawing in `layouts.py` is right.

## Decided by the owner

- Checks run on the user's own computer (December 23). Board files stay there. The account stores results and a small picture, never the design files.
- Three plans (December 23): free with 7 saved boards; 15 US dollars a year for up to 15; 50 US dollars a year for unlimited.
- The results screen is layout A, problems first (December 23).
- It is a free tool first. The home page says so up front and never advertises prices. Paid plans sit behind a quiet "Plans" link and in Settings.
- The home page is about checking your own design. Planted faults are only how we test, so they get a short part near the end.
- The argument against other free tools: they need manual export, meshing and scripts. This one starts from the board file.
- PC only. No phone layout. Windows from half a screen to a large monitor must work.
- The green look and the first layout were rejected as cheap and "vibe coded". Changing only the colours did not fix it.
- A new name, one that hints at the idea without saying what the app does. Not chosen yet. On the owner's list: **Cupel** (the small cup used to test how pure gold is).

## Proposed, not confirmed yet

- Cancelling keeps the paid plan until the year ends. An email comes before each renewal.
- Two parts that share one account: a website (home, sign-up, payment, saved results) and the installed app (checks, results, saved boards, settings).
- Checking a board needs no account. Saving a review does.
- Sign in with email and password or with Google, through an existing sign-in service. Password reset, and deleting a board or the account for good.
- A new check of a saved board updates it and still counts as one board.
- Someone who drops back to the free plan can view every board, but adds none until they are under 7.
- A step before each check to confirm the supplies and their currents.
- View-only link to a review. Report download.
- Settings: default manufacturer, own limits, air temperature, allowed heating, units, light or dark.

## Look, waiting for the owner's yes

Draft: `2026-12-23-home-page-draft.html` in this folder. White board, gold copper, black lettering, red only for problems. Typeface: Archivo, slightly narrow for headings, free to ship with the app. Drawings use real board copper and one line style. No cards, shadows, gradients or decoration. The track demo uses the app's own heating rule.

Checked on December 23: of the free tools read (VelaTrace, KiPI, PollEx for ECAD, PCB Preflight), none states that it covers heat, power, fast signals and manufacturing together for both KiCad and Altium. So the page says we haven't found another one, not that there is none. Check again before launch.

## Open questions, in this order

1. Home page look and the name, then saved boards and settings.
2. Open source or not, because a paid limit is easy to remove from open code.
