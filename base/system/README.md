# The Pi itself

`pinest` does this from the `[system]` settings, in `pinest/install.py`:

- Security updates every day. It never restarts the Pi by itself.
- Wi-Fi power saving off, for quicker answers.
- Bluetooth, rpcbind and the NFS helpers off, unless a network drive is in use.
- A password instead of automatic login when the Pi starts.
- Memory limits available, so an app can't take all of it. This one has no setting, and needs a restart of the Pi.

`restart.conf` is the rule that starts Caddy again after a crash.
