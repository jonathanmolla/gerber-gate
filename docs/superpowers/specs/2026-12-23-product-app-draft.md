# PCB Verify as a product: draft

Status: collecting what the owner wants, one question at a time. Nothing here is approved or built yet.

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
- Three layouts for the check screen were drawn: A problems first, B board first, C guided steps. The owner has not chosen.

## Open questions, in this order

1. Where do checks run and where are board files kept?
2. Signing in, price and payment.
3. Layout of the check screen, then home, saved boards and settings.
4. Open source or not, because a paid limit is easy to remove from open code.
