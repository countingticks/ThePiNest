# Your router

`pinest router` prints the exact values for your home. This page helps you find where they go.

## The two changes

1. **Reserve the Pi's address.** The router then always gives the Pi the same one. It's called address reservation, static lease,
   fixed address or DHCP binding.
2. **Give your devices the Pi as DNS server.** That's in the DHCP settings of the home network (LAN). The DNS setting on the internet
   (WAN) page is a different one: leave it as it is.

Do the second one last, when `pinest doctor` finds no problems on the Pi. Devices notice after they reconnect: turn their Wi-Fi off and on.

**Why a second DNS server?** Without it, the internet stops for everyone when the Pi is off. With it, some devices now and then use it and
see ads. We recommend having it. `pinest router` suggests the router itself, if it answers DNS.

## Where to find it

Every router can be different, even two of the same brand, but they nearly all have the same two settings under one of these names.

1. **Open the router's page.** `pinest router` shows its address, which it reads from the Pi's own connection. The password is often on a sticker
   on the router. Some routers, mostly Wi-Fi sets with several boxes, only have an app: the same settings are in there.
2. **Find the page about DHCP.** Look under LAN, Local network, Home network, Network or Advanced. If there's a simple and an advanced view, choose
   the advanced one.
3. **Reserve the address there.** If the router shows a list of connected devices, choose the Pi in it. Otherwise fill in the MAC address and the IP
   address from `pinest router`.
4. **Change the DNS servers there.** They're close to the range of addresses that the router hands out.

| What you need | What routers call it |
|---|---|
| Always the same address | Address reservation, DHCP reservation, static lease, static DHCP, fixed address, IP binding, "always assign this device the same address" |
| DNS for your devices | DNS server, name server, primary and secondary DNS, DHCP option 6 |

**Can't find it?** Search the web for your router's model with "DHCP reservation" and "LAN DNS server". The model is on the sticker.

**Not this one:** the DNS servers on the page about the internet connection (WAN). With those changed, everything seems to come from the router, and
the Pi can't tell your devices apart. On some routers the internet then also stops when the Pi is off.

## When the router can't do it

**It can't reserve an address.** Give the Pi a fixed one that the router never gives to others. Look up the range its DHCP hands out, such as
`.100` to `.199`, and pick one outside it. On the Pi, with
your own values instead of these (`nmcli connection show` lists the names, and `ip route` shows the router after "via"):

```bash
sudo nmcli connection modify "NAME" ipv4.method manual ipv4.addresses 192.168.1.50/24 ipv4.gateway 192.168.1.1 ipv4.dns 192.168.1.1
sudo nmcli connection up "NAME"
```

An SSH connection drops when the address changes. Connect to the new one, then run `sudo pinest setup`.

**It can't change DNS.** Some routers from internet providers don't allow it. You can:

- set the DNS server on each device, in its Wi-Fi settings. This is the safe way.
- let Pi-hole hand out the addresses instead of the router (Pi-hole's settings, DHCP). Turn off DHCP in the router first.
  **Devices then can't join your network while the Pi is off.**
- put your own router behind the provider's one.

## IPv6

Many routers also announce a DNS server over IPv6, often themselves. Devices that use it skip the Pi. If `pinest doctor` mentions it, look
in the router's IPv6 settings for the home network and turn off the announced DNS server (also called RDNSS or DHCPv6 DNS). If there's no such setting,
turning off IPv6 for the home network also works.

## Devices that still see ads or can't open your pages

- Turn the device's Wi-Fi off and on, so it asks the router again.
- Android: set Private DNS to Off, in the network settings. On Automatic it can prefer another server.
- Browsers: turn off "secure DNS" or "DNS over HTTPS".
- iPhone and Mac: iCloud Private Relay goes around the Pi. You can turn it off for your home network only.
- A VPN on the device goes around the Pi as well.
- Ads inside videos, such as on YouTube, come from the same place as the video. DNS can't block those.
