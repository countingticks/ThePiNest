# Installing ThePiNest

About half an hour, most of it waiting. You need:

- a Raspberry Pi 5 with its power supply. Others haven't been tried yet
- an SD card of 16 GB or more. A new one, or one whose contents may go
- a router whose settings you can open, and another computer to work from

A Pi that you already use works too: setup shows everything it will change before it starts. It stops when another program already uses the
ports for DNS or web pages, and keeps the settings of a Pi-hole that's already there.

## 1. Prepare the card

1. Install [Raspberry Pi Imager](https://www.raspberrypi.com/software/) on your computer and start it.
2. Choose the Raspberry Pi 5, then **Raspberry Pi OS (64-bit)**, then your card. It has to be the current version, based on Debian 13 (trixie).
3. In its settings, choose a user name and a password, turn on **SSH**, and fill in your Wi-Fi if you don't use a cable. A cable is better: when the
   Pi's Wi-Fi is slow, so is every lookup in your home.
4. Write the card, put it in the Pi, and turn the Pi on. The first start takes a few minutes.

## 2. Connect to the Pi

In a terminal on your computer (on Windows: PowerShell), with your own user name instead of `NAME`:

```bash
ssh NAME@raspberrypi.local
```

If you chose another hostname in the Imager, use that instead of `raspberrypi`. If the name isn't found, look up the Pi's address in your router and use
that: `ssh NAME@192.168.1.50`. With a screen and keyboard on the Pi, you can also open a terminal there.

## 3. Download and install

On the Pi, one line at a time. The third one has to say `OK`:

```bash
curl -fLO https://github.com/countingticks/ThePiNest/releases/latest/download/thepinest.tar.gz
curl -fLO https://github.com/countingticks/ThePiNest/releases/latest/download/thepinest.tar.gz.sha256
sha256sum -c thepinest.tar.gz.sha256
tar -xzf thepinest.tar.gz
sudo ./thepinest/install.sh
```

It asks a few questions, and pressing Enter is a good answer to nearly all of them. The password is for the dashboard and Pi-hole. Then it shows what
will change, and starts after you say so. It takes a few minutes. If your connection drops, it goes on by itself.

![The progress of the installation, step by step](images/installing.png)

## 4. Change your router

At the end it prints two changes for your router, with the exact values. To see them again: `pinest router`. [Your router](router.md) helps you find
where they go.

Then turn Wi-Fi off and on again on your devices, and restart the Pi if setup asked for it.

## 5. Check

```bash
pinest doctor
```

It tests everything, and says how to solve what's wrong. When it finds no problems, open `http://home.internal` on any device at home.

You can delete the download: `rm -r thepinest thepinest.tar.gz*`

## Later

**Updates.** The dashboard says at the top when there's a new version. Sign in and press **Update**, or run `sudo pinest update`. The very first update, from
0.1.0, only works with the command. It keeps your settings, and nothing is ever installed without you asking.

- A download that fails or is damaged changes nothing.
- When the new version can't be installed or doesn't work afterwards, the version before comes back by itself, with its own files, services and Pi-hole
  settings. Two things don't go back: packages that the new version installed stay, and so does what the dashboard saved meanwhile.
- When it's interrupted, for example by a power cut, the same button or command finishes it.

The Pi installs its own security updates.

**Pi-hole's updates.** The apps page says when there's a new version. Sign in and press **Update** there, or run `sudo pinest update pihole`. Ad blocking can stop for a moment meanwhile.
When the new version doesn't work here, the one before comes back with all its settings and lists. Only the statistics of those minutes are lost.

**Backups.** An SD card can break at any time. This makes one file, and prints the command that copies it to your computer:

```bash
sudo pinest backup
```

- **In it:** your settings, links and blocklists, your password as a hash, and Pi-hole's own settings, names, groups and devices.
- **Only with `sudo pinest backup --history`:** Pi-hole's history. That's every website that was looked up at home in about the last three months, and by which device.
- **Not in it:** apps and what you saved in them, your own sites in Caddy's file, Wi-Fi, and programs you installed yourself.
- The file isn't encrypted, so keep it where only you can read it. Only use backups that you made yourself.

To put it back on a new card, do steps 1 to 3 of this guide, but press Ctrl+C when setup asks its first question. Copy the file to the Pi, then:

```bash
sudo pinest restore pinest-backup-2026-12-24-1830.tar.gz
```

It works on a Pi that's in use too. It then replaces the settings that are there, after making a backup of them. The Pi keeps its own address. A backup with history replaces the history there too. When something doesn't work, everything
goes back to how it was, and after a power cut the same command finishes it.

**Changing something.** Run `sudo pinest setup` again, or edit `/etc/pinest/pinest.toml` and run `sudo pinest apply`.

**Blocking ads on a new device.** Nothing to do: every device that joins your network gets the Pi as its DNS server from the router. If one still shows ads,
turn its Wi-Fi off and on, and look for a setting called Private DNS or Secure DNS, on the device or in its browser: turned on, it goes around the Pi.
Ads that come from the same place as the videos around them, such as on YouTube, can't be blocked this way.

**If a page won't open.** Names that end in `.home.internal` only work at home, on devices that ask the Pi for names. Type the `http://` too, because some
browsers search the web for the name otherwise. If it still doesn't open, run `pinest doctor` on the Pi.

**Adding your own link to the home page**, for a printer or anything else with a page at home. Add this to the end of `/etc/pinest/pinest.toml`, once for each link,
then run `sudo pinest apply`:

```toml
[[links]]
name = "Printer"
description = "Print and scan"
url = "http://192.168.1.20"
```

**When something goes wrong.** Run the same command again: it finishes what was interrupted. Everything it did is in the log: `sudo less /var/log/pinest.log`.
The log has addresses of your home network in it, but no passwords.

**Removing it.** First take the Pi out of your router's DNS settings, because your devices still ask it for every name. Then: `sudo pinest uninstall`.
