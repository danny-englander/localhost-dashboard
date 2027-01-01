# localhosts

A tiny dark-mode dashboard for the local dev servers you work on, on a Mac. List your projects once, then start, stop, open, screenshot and read the log of each from one page.

Its design is [Swiss Minimal](https://www.swissminimal.ch), one of the [Agentic Design Kits](https://www.agenticdesignkits.com) ([source on GitHub](https://github.com/danny-englander/agentic-design-kits)), in dark mode with the azure accent (see "Styling").

Run `python3 localhosts.py`, then open **http://localhost:9999**. On a Mac it can also start itself at login: see "Starting it at login".

![The Dashboard tab: Refresh, Screenshot all, Add project and Screenshots above "8 of 8 running", then a grid of project cards, each with its name, a widescreen screenshot of the site, its status, command, folder and git branch, Stop, Open folder, Log and Edit buttons, and a closed Screenshots accordion saying when they were taken](home.png)

## Two tabs

The page has two tabs, the kit's numbered tabs: **01 Dashboard** and **02 Add project** (**Edit project** while you edit one). Each tab is its own page, so each has its own address and works without script.

### 01 Dashboard

A card for each project in your `projects.json`, and nothing else, in alphabetical order by name. The file keeps its own order; only the page sorts it. Above the cards:

- **↻ Refresh** checks again what's running (so does reloading the page).
- **▶ Start all** starts every stopped project at once, each card with its own spinner. It's hidden while every project is running.
- **Screenshot all**, with a camera icon, takes screenshots of every running project. It's hidden while none is running.
- **+ Add project** opens the form.
- **Screenshots**, with a folder icon, opens the screenshots folder, `~/.config/localhosts/screenshots/`, in Finder.
- The heading counts what's running: "3 of 8 running".

Each card, top to bottom:

- **The project's name**, a link to its site while it's running.
- **Its widescreen screenshot**, full width, the dark one when the site has a dark mode, linking to the full-size image. Without screenshots taken here, the `screenshot` image from `projects.json` goes there instead (see "Screenshots").
- **Its status**: ● Running on localhost:4321 (in the accent color), ◐ Starting…, ● Stopped (in vermilion), × Stopped with an exit code (see the log), or × Folder not found.
- **Its command, folder, git branch** ("on main") and, while it's stopped, its port when it has one.
- **Buttons**: **▶ Start** or **■ Stop**, **Open folder** (in Finder), **Log ↗** (once there is one) and **Edit**.
- **A Screenshots accordion**, closed until you open it, holding all three screenshots and the button that takes them (see "Screenshots").

**Start, Stop and Screenshots work in place.** The button shows a spinner and "Starting…", "Stopping…" or "Taking screenshots…" while the server works, and the card's other buttons dim. Then the card and the running count update, without reloading the page or losing your place on it, and an open Screenshots accordion stays open. Start follows the project until it's up, for up to 90 seconds; Stop, until it's down, for up to 20. A project that's starting when the page loads (started in another tab, say) is followed the same way. Screen readers hear each change, such as "Filmstrip: ● Running on localhost:5050".

### 02 Add project

![The Add project tab: "Add a project", a note that it saves to ~/.config/localhosts/projects.json and keeps the old file as projects.json.bak, then the Name, Folder and Command fields, Folder and Command marked required, each with a hint under it](form.png)

A form for a new project, writing to `projects.json`. Its fields are the file's keys (see "Projects" below): **Name**, **Folder** and **Command** (both required), **Port** and **Screenshot image**, each with a hint under it. The Folder field suggests the folders in `~/Projects` as you type.

A mistake comes back marked on its field, with everything you typed kept: a missing or relative folder, a folder that doesn't exist, a missing command, a port that isn't a number from 1 to 65535 (or is the dashboard's own 9999), or an image that isn't a PNG, JPEG, WebP, GIF or AVIF file. A saved project lands on the Dashboard at its card.

**Edit** on a card opens the same form filled in, with **Save changes** and a **Delete project** button, which asks first. Deleting takes the project out of `projects.json`; its folder, log and screenshots stay.

No dependencies: just Python 3 and macOS's built-in `lsof`. See "Requirements".

## Projects: projects.json

Your projects live in `~/.config/localhosts/projects.json`. The Add project tab writes this file for you, and you can also edit it by hand. It looks like this:

```json
{
  "projects": [
    { "name": "Marketing site", "dir": "~/Projects/marketing-site", "command": "npm run dev", "port": 4321, "screenshot": "screenshots/marketing-site.png" },
    { "name": "API", "dir": "~/Projects/api", "command": "uv run uvicorn app:app --reload --port 8000" }
  ]
}
```

- `dir` and `command` are required: the folder to run in and what you'd type there in a terminal.
- `name` is what the page shows. Without it, the folder's name.
- `port` is optional, and most projects can leave it out: dev servers like Astro, Vite and Next.js pick a free port each time they start, and the dashboard finds it anyway. Without a `port`, the project is running when a dev server (Node, Python, Ruby, PHP, Deno, Bun, Java, Go, Hugo, Jekyll, Caddy, nginx and similar: `DEV_COMMANDS` in `localhosts.py`) started in its folder is listening, and Stop ends that server; other programs open in the folder, like an editor or an AI agent, are left out so Stop never ends them. Give a `port` when the server always uses the same one and the folder can't find it: it runs from another folder (a subfolder of a monorepo, say), or it isn't one of those dev tools. With a `port`, the project is running when something is listening on that port, and Stop ends what's listening there. Without one, ports from 49152 up are left off the card. The system hands them out to helpers a dev server opens next to the site, like Netlify's local storage server, which only answers "access denied" in a browser. If a site itself uses a port that high, its card stays on "Starting…" until you give it a `port`.
- `screenshot` is optional: an image shown full width under the project's name, until you take screenshots from its Screenshots accordion (see "Screenshots"). A path relative to `projects.json`'s folder (`screenshots/site.png` is `~/.config/localhosts/screenshots/site.png`), or a full path. PNG, JPEG, WebP, GIF or AVIF. SVG isn't accepted, since an SVG can carry script that would run as the dashboard. A missing file shows "Screenshot not found" on the card.

The form saves the file one project per line, as above, in the order you added them (the Dashboard sorts them by name). It keeps any other keys an entry has, and keeps the previous file as `projects.json.bak` beside it. If the file changed since you opened the form (edited by hand, or in another tab), the save is refused so it never lands on the wrong project. A file the form can't read, such as one with a JSON mistake, is never written over. Renaming a project starts a new log file, since logs are named after the project.

Without a `projects.json`, the Dashboard says there are no projects yet and links to the form, which creates the file. To start from the example instead, copy [`projects.example.json`](projects.example.json) from this repository and edit it:

```bash
mkdir -p ~/.config/localhosts/screenshots
```

```bash
cp projects.example.json ~/.config/localhosts/projects.json
```

The file is read on every page load, so edits by hand show up when you press Refresh. The file lives outside the repository because it holds your own folders and commands.

**How Start runs a command.** It opens your login shell (zsh on a Mac) as if in a new terminal, so your `PATH`, nvm, Homebrew and the like are set up, changes to `dir`, and runs `command`. When the folder or one above it has an `.nvmrc`, it runs `nvm use` first, so each project gets the Node version it asks for. A server takes a few seconds to come up: the card shows ◐ Starting… and updates itself once it's up. (Without script, press Refresh.)

**Every site gets its own port.** When a command runs Astro, Vite or Next.js, directly or through a `package.json` script like `npm run dev`, Start finds a port that nothing else uses and adds it to the command (`npm run dev -- --port 4326`; the log shows it). It looks from the tool's usual port up: 4321, 5173 or 3000. Dev servers look for a free port themselves, but one started with `--host` and one without can settle on the same port, and then `localhost` opens only one of them. Start leaves a command alone when the project has a `port`, when the command or script names a port itself, and when it runs anything else. If servers you started some other way do share a port, the card of the one `localhost` doesn't reach links to `127.0.0.1` instead.

**Stop** ends the command and everything it started. For a project you started some other way, such as in a terminal, it stops the processes listening on that project's ports.

**Logs** are in `~/Library/Logs/localhosts/`, one file per project. The Log button shows the last 64 KB.

Projects the dashboard started keep running if the dashboard restarts, but it no longer knows it started them: Stop then works like it does for a server you started yourself, through the project's ports.

## Safety

The page can run commands and write `projects.json`, so the server only accepts its buttons (Start, Start all, Stop, Screenshots, Open folder) and its form (save, delete) from its own page: a request needs the dashboard's address as its `Origin` and `Host`, and the page can't be shown inside another site's frame. Another website you visit can't press the buttons or change a project for you, and only the commands in your own `projects.json` can run. The server only listens on 127.0.0.1, so other computers can't reach it.

## Screenshots

The dashboard takes three screenshots of each project's home page, at these sizes, and three more in dark mode when the site has one:

| Name | Width × height | Pixel density | Touch |
| --- | --- | --- | --- |
| Mobile | 390 × 844 | 2× | Yes |
| Tablet | 768 × 1024 | 2× | Yes |
| Widescreen | 1920 × 1080 | 1× | No |

**Light and dark.** The first set is taken in light mode. Then the page is loaded again with the system set to dark (`prefers-color-scheme: dark`), as a Mac in Dark Mode would ask for it. When the page's background or text color changes, the site has a dark mode (as the Swiss Minimal kit's sites do), and the three sizes are taken again in dark. When nothing changes, there's no dark set, and any from before are removed. A site with only a theme toggle and no system setting gets the light set alone, since the screenshots don't press the toggle.

On a card:

- The widescreen one sits full width under the project's name, in dark mode when the site has one.
- All three are in the **Screenshots** accordion under the card's buttons (the kit's PageAccordion). Closed, it says when they were taken ("Taken Dec 8, 12:34", plus "· light and dark" when there are both), "None taken yet", or "Last try failed". Open, it shows them side by side, in a Light row and a Dark row when there are both, each a link to the full-size image, with **Take screenshots** (or **Retake screenshots**) while the project is running. When it's stopped, the accordion says to start it to take them again. A stopped project with no screenshots has no accordion.

**Screenshot all**, beside Refresh, takes them for every running project, three at a time. Each site takes about five seconds, or about eight with a dark mode. To take them without the page, for example from a scheduled job:

```bash
python3 localhosts.py --screenshots
```

- They're saved in `~/.config/localhosts/screenshots/`, one folder per project, named after its folder's path in `~/Projects` (`swiss-minimal-site/mobile.png`, `tablet.png`, `wide.png`, and `mobile-dark.png`, `tablet-dark.png`, `wide-dark.png` for dark mode). Taking them again replaces them. The page shows them at `http://localhost:9999/screenshots/…`.
- Screenshots taken here replace the `screenshot` image from `projects.json`, which otherwise takes the widescreen one's place.
- They use Google Chrome without opening a window, through its DevTools pipe. Chromium, Microsoft Edge or Brave work too. Each size is emulated as a device, so a page's `<meta name="viewport">` and its media queries apply as on a real phone or tablet. Plain `--window-size` can't do that: Chrome won't make a window narrower than 500px.
- Each size loads the page fresh, waits for it and its fonts to load, then one more second for scripts and animations. The screenshot is the first screen, not the whole page.
- Dev-server toolbars (Astro's, the Next.js indicator, Nuxt DevTools) are hidden in the screenshots. Error overlays aren't, so you'll see a broken page as broken.
- To change the sizes, the folder or the wait, edit `SIZES`, `PROJECTS_DIR` and `SETTLE` at the top of `localhosts.py`. `PROJECTS_DIR` is also the folder the form's Folder field suggests from.

## Styling

The page uses the [Swiss Minimal](https://www.swissminimal.ch) design kit in dark mode with the azure accent: a page title, the kit's numbered tabs, then its card grid with a PageAccordion on each card on the Dashboard, and its underline form fields (with its ⁕ required mark) on Add project.

- `swiss/kit/theme.css` and `swiss/kit/fonts.css`: copied from the kit, unchanged. The kit runs as plain CSS here, with no Tailwind.
- `swiss/fonts/`: Overused Grotesk and Source Code Pro, each with its license (SIL OFL 1.1).
- `site.css`: the section header grid, which the kit writes with Tailwind classes, written out with the kit's tokens, plus the tabs as links, the cards' extras (the full-width screenshot, the Screenshots accordion, the spinner) and the form's layout and errors.
- Icons are glyphs from Overused Grotesk itself (▶ ■ ● ◐ × ↻ ↗), so they match the type. The font has no folder or camera, so those two (on the Screenshots and Screenshot all buttons) are small SVGs drawn in 2px flat strokes, in the button's own color, like the GitHub logo in the footer.
- `dashboard.js`: makes Start, Stop and Screenshots work in place, and asks before Delete project. Without it, every button still works by reloading the page. The spinner turns slower when the system asks for reduced motion.
- `favicon.svg`: the kit's square favicon.

To pick up a newer version of the kit, copy those two CSS files and the fonts over again.

## Running it

From the repository's folder:

```bash
python3 localhosts.py
```

Then open **http://localhost:9999**. It runs until you press Ctrl+C or close the terminal. After editing `localhosts.py`, stop it and start it again to see the change.

To use a different port, change `PORT` at the top of `localhosts.py`.

## Starting it at login (optional, macOS)

A login item starts the dashboard when you log in and restarts it if it stops, so it's always at http://localhost:9999 without a terminal open. It's a launchd agent: one `.plist` file in `~/Library/LaunchAgents/`. That file isn't in the repository, since it holds your own paths.

1. Save this as `~/Library/LaunchAgents/com.localhosts.dashboard.plist`, replacing `/Users/YOU/Projects/localhosts` with the folder you cloned the repository into, and `/Users/YOU` with your home folder:

   ```xml
   <?xml version="1.0" encoding="UTF-8"?>
   <!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
   <plist version="1.0">
   <dict>
       <key>Label</key>
       <string>com.localhosts.dashboard</string>
       <key>ProgramArguments</key>
       <array>
           <string>/usr/bin/python3</string>
           <string>/Users/YOU/Projects/localhosts/localhosts.py</string>
       </array>
       <key>WorkingDirectory</key>
       <string>/Users/YOU/Projects/localhosts</string>
       <key>RunAtLoad</key>
       <true/>
       <key>KeepAlive</key>
       <true/>
       <key>StandardOutPath</key>
       <string>/Users/YOU/Library/Logs/localhosts.log</string>
       <key>StandardErrorPath</key>
       <string>/Users/YOU/Library/Logs/localhosts.log</string>
   </dict>
   </plist>
   ```

   `/usr/bin/python3` is the Python that comes with macOS's command line tools. To use another Python, put its full path there (`which python3` prints it); launchd doesn't read your shell's `PATH`.

2. Stop any copy you started by hand, since both need port 9999. Then turn the login item on:

   ```bash
   launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.localhosts.dashboard.plist
   ```

   It starts right away and again at every login. macOS shows a notification that a background item was added; you can see it under System Settings → General → Login Items & Extensions.

Output and errors go to `~/Library/Logs/localhosts.log`.

Restart it, after editing `localhosts.py` or pulling changes:

```bash
launchctl kickstart -k gui/$(id -u)/com.localhosts.dashboard
```

Turn it off (until you turn it on again with the `bootstrap` command above):

```bash
launchctl bootout gui/$(id -u)/com.localhosts.dashboard
```

To remove it for good, turn it off and then delete the `.plist` file.

## Requirements

- **macOS.** It should mostly work on Linux, as it relies on `lsof`, which you may need to install, but it hasn't been tested there. It doesn't work on Windows.
- **Python 3.8 or newer.** It uses only Python's standard library, so there's nothing to install.
- **Git**, for the branch line. It calls `/usr/bin/git`, which macOS offers to install with the Xcode command line tools the first time it's used. Without git, the page still works and leaves the branch line out.
- **Google Chrome** (or Chromium, Edge or Brave), for screenshots only.
- **Port 9999 free.** Otherwise it stops with "Address already in use". With the login item on, that includes running a second copy by hand.

## License

MIT, see [LICENSE](LICENSE). The Swiss Minimal kit files in `swiss/kit/` are MIT too. The fonts in `swiss/fonts/` are under the SIL Open Font License 1.1, each with its license file beside it.
