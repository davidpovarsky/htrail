# Decisions

Append-only. Major product and architecture choices, with the alternatives that were ruled out.

## 2026-12-24: The app opens on a quiet household home screen

- **Decision (owner):** the home screen is organised around the people in the household, in a quiet native look (system lists, one green accent, light and dark).
- **Rejected:** keeping the developer-style connection form as the first screen; a large on/off "shield" screen without people; a playful family look. Reasons beyond the owner's preference: not recorded.
- **"Filtering is on" needs evidence.** `PurelineDeviceSummary` says "on" only after a fresh answer from the filter. A connected VPN alone is shown as checking or not confirmed.
- **People, levels and per-app choices are not in shipped builds.** The server has one policy and no customer accounts, so the controls would change nothing. `PurelineHousehold` is nil outside DEBUG; rejected: showing disabled or simulated controls to customers.
- **The connection screen is kept, not deleted.** Profiles, certificates and on-device mode are reached from "Connection settings". The inherited capture and API tools are DEBUG only.
