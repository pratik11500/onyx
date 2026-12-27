# onyx

A black, Quickshell-style desktop for **Linux Mint Xfce (X11)**, built for old laptops. Made and used on a Pentium B950 with 6 GB RAM.

![desktop](assets/desktop.png)

## Install

```bash
bash <(curl -fsSL https://raw.githubusercontent.com/pratik11500/onyx/main/install.sh)
```

Or `git clone https://github.com/pratik11500/onyx && cd onyx && ./install.sh`. Log out and back in once afterwards.
Add `--login` to also style the login screen.

The installer asks for your `sudo` password, installs packages, backs up your Xfce settings, moves your main panel to the top and rearranges it.

## Features

- Left bar with open apps (one icon per window), volume, battery and power button
- Uptime on the left bar; click it to see when the PC booted
- Top bar with a centred clock and calendar, disk and RAM meters
- Click the disk or RAM meter for details: live usage, top apps, and what is filling the disk
- Popups for volume, battery (with time left), calendar and power
- Hover previews of windows
- Workspace dot that slides, rounded screen corners, volume and brightness slider
- App launcher, Incognito badge and browser profile badge
- 3D Alt+Tab switcher and workspace overview

![overview](assets/overview.png)
![switcher](assets/switcher.png)

## Shortcuts

| Keys | Action |
|---|---|
| Alt+Tab | App switcher |
| Alt+W | Workspace switcher |
| Alt+Shift+W | Workspace overview |
| Super+Space | App launcher |
| Ctrl+Alt+N | Private window with badge (temporary profile) |
| Super+Shift+S | Screenshot |

Switcher settings: `~/.config/wsoverview/settings.ini`.

## Limits

- X11 and Xfce only. Designed around one monitor.
- Profile badges work with Chromium-based browsers that report the profile name in the window title, with accessibility support on. Accessibility can slow the browser a little.
- Copying a profile picture from the toolbar works in Helium only. It takes a tiny screenshot of that button and saves it in `~/.cache/profile-avatars`. Other browsers use the account picture or a letter.

## Problems

Logs are in `/tmp/onyx-*.log`.

## Uninstall

```bash
bash ~/.local/share/onyx/uninstall.sh
```
