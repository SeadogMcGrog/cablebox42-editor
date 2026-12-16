# CableBox 42 Editor (Kodi add-on)

Serves the CableBox 42 channel editor page from your Kodi box so you can edit your lineup, settings and logos from a phone or computer on your network.

- **It opens a port while it runs.** Start it from Add-ons: a dialog shows the address (`http://<box>:8042`) and a four-digit PIN. Press Cancel/Back, wait 15 idle minutes, or exit Kodi and the server stops. Nothing runs otherwise.
- Private-network devices only; PIN required on every request; five wrong tries lock it until restarted.
- It can only: read/replace CableBox 42's `channels.json`, read/change the settings the page lists, read the library, list the logo folder add new pictures to it (never overwriting), and write its own backups. The only place it may write inside CableBox 42's data is that `logos` folder.
- Backups: `userdata/addon_data/script.cablebox42.editor/backups/`. Logos uploaded when CableBox 42 has no Logo folder go in CableBox 42's own `addon_data/script.cablebox42/logos/` folder (the only thing the editor adds there), so removing the editor never loses them.
- Remove it like any add-on; it leaves only its backup folder (and any uploaded logos, which belong to CableBox 42).

Needs CableBox 42 installed and enabled (1.2.2 or later; the channel banner *Off* needs 1.2.3). See the main README for details.
