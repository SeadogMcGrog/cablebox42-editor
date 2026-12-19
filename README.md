# CableBox 42 Editor

**[CableBox 42](https://github.com/SeadogMcGrog/script.cablebox42)** turns the movies and TV shows already in your Kodi library into a live retro cable lineup: shows air on a real clock with commercial breaks, bumpers and station IDs, with a program guide channel, a weather channel, static between channels and a sign-off card when a station goes off the air. It is in the official Kodi add-on repository (Kodi 21 Omega); see the [overview video](https://youtu.be/728ycRE_oTc) and the [support thread](https://forum.kodi.tv/showthread.php?tid=389521).

This is its companion editor. It lets you edit your CableBox 42 channels, settings and logos from a phone or computer instead of the TV remote. It needs CableBox 42 1.2.2 or later (the channel banner *Off* needs 1.2.3), and it is experimental.

**On your box (recommended):** install the add-on from [Releases](https://github.com/SeadogMcGrog/cablebox42-editor/releases), open it in Kodi, and go to the address it shows. Enter the PIN and edit. Saving goes straight to the box, with a backup first. Details are under *Server mode* below.

**Without installing anything:** open the [online editor](https://seadogmcgrog.github.io/cablebox42-editor/) (or `index.html` from this repository), import copies of your `channels.json` and `settings.xml`, edit, then export and copy the files back to the box yourself. This standalone page can't reach a box. The steps are under *Use it*.

**Private:** your files stay between your browser and your box. The page loads nothing from other sites, keeps nothing in the browser between visits, and sends nothing anywhere else. (Technically: a strict Content-Security-Policy lets it talk only to the server it came from. Opened from a file or GitHub Pages there is none, so it makes no request at all; served by the add-on it talks to that box only.)

A separate tool for CableBox 42: not part of the `script.cablebox42` add-on and not in the Kodi repository.

## The Guide tab
- **Week plan (from the rules):** pick a weekday and see, per channel, the pinned shows (yellow), time blocks (teal) and off-air hours (hatched) your rules set. It works anywhere, including the standalone page. The rest of the day is filled automatically by CableBox 42, so it shows blank here. Click a cell to open that rule in the channel editor (highlighted), or click an empty spot to pin a show at that time on that day.
- **On the box (what is really planned):** only when the page is served by the add-on. It reads the schedule CableBox 42 has planned (read only: the add-on only opens `<channel id>.json` files in CableBox 42's `schedules` folder, for the ids in your `channels.json`) and shows the next hours on a half-hour clock in the box's time, with a red "now" line. Click a programme for its details: open its channel, or pin that show at that time every week (this adds a pinned show to the channel, which you then save like any other edit). *Refresh* re-reads the plan. After you save a change the box re-plans on its own (with the TV off), then press Refresh.

## Install and open the add-on
1. Download `script.cablebox42.editor-0.1.3.zip` from [Releases](https://github.com/SeadogMcGrog/cablebox42-editor/releases) (don't unzip it).
2. In Kodi: **Add-ons** → the open-box icon (top left) → **Install from zip file** → pick the zip. Kodi may ask you to allow unknown sources the first time.
3. To start it: **Add-ons → Program add-ons → CableBox 42 Editor**. (Look under *Program add-ons*, not *Video add-ons*.) A dialog shows an address like `http://192.168.1.20:8042` and a four-digit PIN.
4. On a phone or computer on the same network, open that address in a browser and enter the PIN. You enter it once per visit.
5. Press **Cancel** on the dialog (or Back) when you are done: that stops the server. It also stops by itself after 15 minutes without use, and when Kodi exits.

To remove it: **Add-ons → My add-ons → Program add-ons → CableBox 42 Editor → Uninstall**.

## Use it (standalone page)
1. **Close Kodi**, then **back up** `channels.json` (Kodi's `userdata/addon_data/script.cablebox42/`).
2. Open the page, **Import channels.json…** (file or paste). It starts blank: it never ships anyone's lineup.
3. **Import library…** so the page knows what you own: in Kodi, *Settings > Media > Library > Export library > Single file*, then choose the XML it writes (`videodb.xml`). With a library loaded the pickers list your shows, genres, networks, studios, tags and sets, a show or genre that isn't in it gets a red error (the channel would plan empty), and each source shows how many shows/movies it matches. The library stays in the browser: not uploaded, not saved into `channels.json`.
4. Edit. **Export / copy…** downloads `channels.json`; copy it over the old one, start Kodi. The add-on says `Schedules: channels changed - refreshing` and re-plans only the channels you changed; a rename or renumber alone re-plans nothing.

## What it keeps
It edits the loaded file in place: fields and source types the page doesn't know survive Import then Export unchanged, and the *Advanced* box on each channel shows every field as raw JSON. Existing ids are never changed. New channels get an 8-hex id, new pinned slots a 6-hex id, a duplicate gets new ones. A missing field is shown as the add-on's default for the channel type.

## Settings tab
**Import settings.xml…** (the add-on's `settings.xml`, next to `channels.json`) opens the Settings tab: the add-on's visible settings in its own groups (guide and weather music folders, logo folder, breaks, on-screen options, holidays, start-up, advanced), labelled from the add-on's own strings. Everything else in the file (hidden settings, tool rows) is kept as it is, and a value equal to the default is marked `default="true"` the way Kodi writes it. Export and copy it with Kodi closed, like `channels.json`. The list is generated from the add-on: `python tools/gen_settings_spec.py PATH/TO/script.cablebox42` (made for 1.2.3). *Off* for the channel banner is a 1.2.3 choice: on a 1.2.2 box the server refuses it and the page doesn't offer it; the standalone page can't know the box's version, so it lists *Off* with the note "needs CableBox 42 1.2.3". A value the page doesn't recognise is shown as it is and kept unchanged. Dependent settings (for example the corner of the logo bug) are listed but not greyed out.

## Server mode (the companion add-on)
`addon/script.cablebox42.editor/` is a small Kodi add-on (id `script.cablebox42.editor`, not in the Kodi repository: install the zip from the [Releases](https://github.com/SeadogMcGrog/cablebox42-editor/releases) page, or make it with `python tools/build_addon.py`). **It opens a port while it runs.** Open it from Add-ons: a dialog shows the address (`http://<box>:8042`) and a four-digit PIN, and the server runs only while that dialog is open. Cancel or Back stops it, so does 15 minutes without activity (with a warning), and so does Kodi exiting. Nothing runs the rest of the time.
- It answers only devices on a private network, needs the PIN on every request (five wrong tries lock it until you restart it), and can touch only: read and replace `channels.json`, read and change the settings this page lists, read the library, read the planned schedule (read only), list the logo folder and add new pictures to it, and its own backup folders. No path or file name from a request is used.
- The page then loads the lineup, settings and library by itself and adds **Save to the box**, **Load from the box** and **Restore…**. Standalone Import / Export still work.
- Every save first copies `channels.json` and `settings.xml` into `addon_data/script.cablebox42.editor/backups/<date_time>/` (the newest 20 are kept; if the backup can't be written, nothing is saved). If `channels.json` changed on the box since you loaded it, the save is refused; you can download your edits, reload, or save anyway.
- Settings are sent as changed values only and applied with Kodi's own `setSetting`, never by replacing `settings.xml` under a running Kodi.
- **Kodi picks changes up on its own, but CableBox 42 applies lineup and settings changes only while the TV is off** (about a minute or two after switching it off, seen in the rig). That is the add-on's own rule. With the TV off a saved change is picked up within seconds.
- **Logos:** in server mode a channel's Logo row gets *Choose or upload…*. It lists the pictures in CableBox 42's logo folder (the *Logo folder* setting) with previews. Nothing needs setting up: if no Logo folder is set, or it is on a network share, the editor uses a `logos` folder inside CableBox 42's own data (`addon_data/script.cablebox42/logos/`, made on first use, the one exception to "nothing else in CableBox 42's folder"), and each channel points straight at its file, and picking one sets the channel's `logo` path. *Upload* adds a picture to that folder: the server checks the bytes really are a PNG, JPEG, GIF or WebP (2 MB at most; SVG is refused, Kodi can't show it), names the file itself from the channel's name (letters, digits, spaces, dashes only), and **never replaces or deletes an existing file** (if the name is taken you are told and can use the one there). CableBox 42 may take a couple of minutes to notice a new file in the folder.
- Tests: `python tests/test_server.py` (the real server in a temp folder).

## Library JSON (instead of the XML)
```json
{"shows":  [{"title":"Seinfeld","year":1989,"genre":["Comedy"],"studio":["NBC"],"tag":[]}],
 "movies": [{"title":"Heat","year":1995,"genre":["Crime"],"studio":[],"tag":[],"set":""}]}
```

## Tests
`deno run -A tests/test.js` (no install, no network): round trip of every lineup in `../kodi-test` and `../rig`, edits touch only their channel, ids, library import and match counts, warnings, and no network code in the page.
 
## Status
Checked in the rig (Kodi 21.3, add-on 1.2.2, 12 Dec 2026):
- **Library import:** Kodi's own export (JSON-RPC `VideoLibrary.Export` with a path writes the single file `videodb.xml`; Settings > Media > Library > Export library > Single file is the same) parses to exactly what Kodi reports for its 15 shows and 8 movies (title, year, genres, networks, tags, sets). The rig's library has few studios, tags and sets, so those fields are lightly tested. Match counts were not yet compared with the add-on's own counts, and the 4,200-episode library was not tried.
- **Edits load in the add-on:** a lineup edited only through the page's logic (new channel, duplicate, source added, pinned slot, time block, off-air hours, channel deleted) installed with Kodi stopped, then started: log shows `Schedules: channels changed - refreshing`, no errors, the new and duplicated channels planned, the three changed channels re-planned from after what's on air, untouched channels kept every entry, the deleted channel's schedule was dropped. Rename + renumber alone: every channel's hash stayed the same and no programme changed (only the clip-folder paths follow the new number).
- Not checked: that a series keeps its place after a changed channel (bookmarks), a browser other than the built-in one, mobile layout.

- **Settings:** the rig's `settings.xml` round-trips byte for byte; a copy edited in the page (guide and weather music folders, guide title) was installed with Kodi stopped, and the add-on read the new values after start (checked with `getSetting`). Kodi did not rewrite the file.
- **Weekends:** `days: "weekends"` is accepted by the add-on (Sat, Sun), checked live and across a full week with its own scheduling code.

- **Server mode (rig, Kodi 21.3):** page loaded from the box, wrong then right PIN, lineup, 15-show library and settings loaded by themselves; a lineup save replaced the file in one step, left a backup of the old one and the add-on refreshed; a settings save changed one value and nothing else; clash refused with nothing overwritten, *Save anyway* worked; bad JSON, duplicate number or id, missing id, unknown or wrong settings and paths outside the allowed names were all refused; restoring `channels.json` and a setting worked; Back, and Kodi exiting, closed the port; the page said "the box has gone" and kept its edits. With the TV on a saved lineup change waited until the TV was off, then planned, and the picture never changed.
- **ODROID N2 (CoreELEC, Kodi 21.3), a channel playing:** with the editor running, the page open, and saves plus library reads every 5 s, playback stayed at about 60 fps (one 57.5 sample), the load average stayed near 0.3 per core, and Kodi's memory did not grow. Kodi's CPU rose by roughly 5-15 points of one core with the editor open, against a background that wanders by about 8 points between identical runs. A library of 60 shows and 966 movies was read in 0.5-0.7 s and a save took under 0.15 s. The server stopped about 2.5 s after Cancel. Not measured: Kodi's skipped-frame counter (it has no info label), and an hour of playback with the editor open.
- **Not yet checked:** the 15-minute idle stop live (only its clock is tested); several network adapters; Android and Windows boxes beyond a quick install.

- **Logos (rig):** the picker listed the folder's pictures with working previews and ignored a text file; an upload through the page landed as `Keystone Live.png` with the bytes sent; the same name again was refused and nothing changed; saving the lineup with the new `logo` path caused no replan. The server tests cover bad names (`../`), SVG and non-images, size, and no overwrite.

Licence: MPL-2.0 (see `LICENSE`). Repository: https://github.com/SeadogMcGrog/cablebox42-editor. Experimental: expect rough edges.

## Changelog
- **0.1.3**: *Intros before movies*, a row in each channel's Playing section for its intro folder (CableBox 42 1.2.3; not shown for guide, weather and music channels); the channel banner *Off* (CableBox 42 1.2.3); a 1.2.2 box is not offered it and refuses it, the box's CableBox 42 version is read from Kodi; settings values the page doesn't know are shown and kept unchanged; the settings list is made for 1.2.3.
- **0.1.2:** guide tab (week plan from the rules, the box's planned schedule), *Refresh*, click to open or pin a show.

## Thanks
Thanks to Simon Hova, whose [CableBox 42 Web Channel Manager](https://github.com/SimonHova/CableBox-42-Web-Channel-Manager) inspired this editor. It is a separate project; the two are independent.
