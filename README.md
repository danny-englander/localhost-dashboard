# localhosts

A tiny dark-mode dashboard for the local dev servers you work on, on a Mac. List your projects once, then start, stop, open, screenshot and read the log of each from one page.

Run `python3 localhosts.py`, then open **http://localhost:9999**. On a Mac it can also start itself at login: see "Starting it at login".

![The dashboard listing four local dev servers, each with its page title, port, git branch, program and folder](home.png)

## Two tabs

- **01 Dashboard** shows a card for each project in your `projects.json` and nothing else, in alphabetical order (the file keeps its own order). Each card has its status, its command, folder and git branch ("on main"), and buttons to **▶ Start** or **■ Stop** it, **Open folder** in Finder, read its **Log** and **Edit** it. Its screenshots fold into a **Screenshots** accordion under the buttons. Press **Refresh** (or reload the page) to check again what's running. Start, Stop and Screenshots work in place: the button shows a spinner while the server works, then the card (and the running count) updates, without reloading the page or losing your place on it. A project that's still starting is followed until it's up, for up to 90 seconds.
- **02 Add project** is a form for a new project. Its fields are the ones in `projects.json` below, each with a hint (the Folder field suggests the folders in `~/Projects` as you type), and a mistake (like a folder that doesn't exist) comes back marked, with what you typed kept. **Edit** on a card opens the same form filled in, with a **Delete project** button too. Deleting takes the project off the dashboard; its folder, log and screenshots stay.

No dependencies: just Python 3 and macOS's built-in `lsof`. See "Requirements".

## Projects: start and stop your dev servers

Your projects live in `~/.config/localhosts/projects.json`, one Swiss Minimal card each on the Dashboard. A card's status is ● running in the accent color, ◐ starting, or ● stopped in vermilion. The Add project tab writes this file for you; you can also edit it by hand. It looks like this:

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
- `port` is optional, and most projects can leave it out: dev servers like Astro, Vite and Next.js pick a free port each time they start, and the dashboard finds it anyway. Without a `port`, the project is running when a dev server (Node, Python, Ruby, PHP, Deno, Bun, Java, Go, Hugo, Jekyll, Caddy, nginx and similar: `DEV_COMMANDS` in `localhosts.py`) started in its folder is listening, and Stop ends that server; other programs open in the folder, like an editor or an AI agent, are left out so Stop never ends them. Give a `port` when the server always uses the same one and the folder can't find it: it runs from another folder (a subfolder of a monorepo, say), or it isn't one of those dev tools. With a `port`, the project is running when something is listening on that port, and Stop ends what's listening there.
- `screenshot` is optional: an image shown on the project's card, until you take screenshots with the card's **Screenshots** button (see "Screenshots"). A path relative to `projects.json`'s folder (`screenshots/site.png` is `~/.config/localhosts/screenshots/site.png`), or a full path. PNG, JPEG, WebP, GIF or AVIF. SVG isn't accepted, since an SVG can carry script that would run as the dashboard. A missing file shows "Screenshot not found" on the card.

The form saves the file one project per line, as above, and keeps the previous version as `projects.json.bak` beside it. If the file changed since you opened the form (edited by hand, or in another tab), the save is refused so it never lands on the wrong project. A file the form can't read, such as one with a JSON mistake, is never written over. Renaming a project starts a new log file, since logs are named after the project.

To start from the example instead of the form, copy [`projects.example.json`](projects.example.json) from this repository and edit it:

```bash
mkdir -p ~/.config/localhosts/screenshots
```

```bash
cp projects.example.json ~/.config/localhosts/projects.json
```

The file is read on every page load, so edits show up when you press Refresh. The file lives outside the repository because it holds your own folders and commands.

**How Start runs a command.** It opens your login shell (zsh on a Mac) as if in a new terminal, so your `PATH`, nvm, Homebrew and the like are set up, changes to `dir`, and runs `command`. When the folder or one above it has an `.nvmrc`, it runs `nvm use` first, so each project gets the Node version it asks for. A server takes a few seconds to come up: the project shows ◐ Starting until you press Refresh.

**Stop** ends the command and everything it started. For a project you started some other way, such as in a terminal, it stops the processes listening on that project's ports.

**Logs** are in `~/Library/Logs/localhosts/`, one file per project. The Log button shows the last 64 KB.

Projects the dashboard started keep running if the dashboard restarts, but it no longer knows it started them: Stop then works like it does for a server you started yourself, through the project's ports.

**Safety.** The page can run commands, so the server only accepts Start, Stop and form saves from its own page: a request needs the dashboard's address as its `Origin` and `Host`, and the page can't be shown inside another site's frame. Another website you visit can't press the buttons or save a project for you, and only the commands in your own `projects.json` can run.

## Screenshots

Each card has a **Screenshots** accordion under its buttons, the kit's PageAccordion: closed, it says when they were taken; open, it shows all three side by side, with a **Take screenshots** (or **Retake screenshots**) button while the project is running. It takes three screenshots of the site's home page. Click one to open it at full size.

| Name | Width × height | Pixel density | Touch |
| --- | --- | --- | --- |
| Mobile | 390 × 844 | 2× | Yes |
| Tablet | 768 × 1024 | 2× | Yes |
| Widescreen | 1920 × 1080 | 1× | No |

**Screenshot all**, beside Refresh, takes them for every running project, three at a time. Each site takes about five seconds. To take them without the page, for example from a scheduled job:

```bash
python3 localhosts.py --screenshots
```

- They're saved in `~/.config/localhosts/screenshots/`, one folder per project, named after its folder's path in `~/Projects` (`swiss-minimal-site/mobile.png`, `tablet.png`, `wide.png`). Taking them again replaces them.
- On a card, the widescreen one also sits full width under the project's name. Screenshots taken here replace the `screenshot` image from `projects.json`, which otherwise takes the widescreen one's place.
- They use Google Chrome without opening a window, through its DevTools pipe. Chromium, Microsoft Edge or Brave work too. Each size is emulated as a device, so a page's `<meta name="viewport">` and its media queries apply as on a real phone or tablet. Plain `--window-size` can't do that: Chrome won't make a window narrower than 500px.
- Each size loads the page fresh, waits for it and its fonts to load, then one more second for scripts and animations. The screenshot is the first screen, not the whole page.
- Dev-server toolbars (Astro's, the Next.js indicator, Nuxt DevTools) are hidden in the screenshots. Error overlays aren't, so you'll see a broken page as broken.
- To change the sizes, the folder or the wait, edit `SIZES`, `PROJECTS_DIR` and `SETTLE` at the top of `localhosts.py`.

## Styling

The page uses the [Swiss Minimal](https://www.swissminimal.ch) design kit in dark mode with the azure accent: a page title, the kit's numbered tabs, then its card grid on the Dashboard and its underline form fields on Add project.

- `swiss/kit/theme.css` and `swiss/kit/fonts.css`: copied from the kit, unchanged. The kit runs as plain CSS here, with no Tailwind.
- `swiss/fonts/`: Overused Grotesk and Source Code Pro, each with its license (SIL OFL 1.1).
- `site.css`: the section header grid, which the kit writes with Tailwind classes, written out with the kit's tokens, plus the cards' extras and the form's layout.
- Icons are glyphs from Overused Grotesk itself (▶ ■ ● ◐ × ↻ ↗), so they match the type. The GitHub logo in the footer is the one SVG.
- `dashboard.js`: makes the card buttons work in place. Without it, every button still works by reloading the page.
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
