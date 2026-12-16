# Nmap

## Mental model

A scan is four phases, each separately controllable: **host discovery** -> **port scan** -> **service/version detection** -> **OS detection / NSE**. Most bad results come from letting defaults make a decision that should have been explicit (discovery silently skipping live hosts, DNS slowing everything, UDP ignored).

Defaults worth knowing:
- Privileged: SYN scan (`-sS`), top 1000 TCP ports. Unprivileged: connect scan (`-sT`).
- Discovery (privileged, non-local): ICMP echo, TCP SYN to 443, TCP ACK to 80, ICMP timestamp. On a directly connected Ethernet segment: ARP (IPv4) / ND (IPv6), regardless of `-P*` options.
- Unprivileged discovery: TCP connect to 80 and 443 only.
- Timing `-T3`. Reverse DNS on for live hosts.

## Port states

| State | What Nmap saw | Interpretation |
|---|---|---|
| open | SYN-ACK (TCP), response (UDP) | Service listening |
| closed | RST (TCP), ICMP port unreachable (UDP) | Host reachable, nothing listening |
| filtered | No reply or ICMP admin-prohibited | A filter is dropping; cannot tell open from closed |
| unfiltered | RST to ACK scan | Reachable, state unknown (ACK scan only) |
| open\|filtered | No reply to UDP/FIN/NULL/Xmas | Either open and silent, or dropped |
| closed\|filtered | IP ID idle scan ambiguity | Rare |

Always run with `--reason` when results will drive decisions; it shows *why* a state was assigned (`syn-ack`, `reset`, `no-response`, `admin-prohibited`, with TTL).

## Recipes

```bash
# Host discovery only, local segment (ARP), no DNS
sudo nmap -sn -n -PR 10.20.30.0/24 -oA disc_local

# Host discovery across routed/firewalled space: widen the probes
sudo nmap -sn -n -PE -PP -PM -PS22,80,443,445,3389 -PA80,443 -PU53,161 10.20.0.0/16 -oA disc_routed

# Standard authorized service inventory of known-live hosts
sudo nmap -sS -sV -sC -O -n -Pn -p- --min-rate 1000 --max-retries 2 --reason -iL live.txt -oA full_tcp

# Fast triage first, deep scan second
sudo nmap -sS -n -Pn --top-ports 100 --open -T4 -iL live.txt -oG - | awk '/open/{print $2}' | sort -u > interesting.txt

# UDP, kept practical
sudo nmap -sU -sV --version-intensity 0 -n -Pn --top-ports 50 --max-retries 1 -iL live.txt -oA udp_top50

# Firewall rule mapping: which ports reach the host statefully vs. statelessly
sudo nmap -sA -n -Pn -p 1-1024 --reason <target>

# One service, all detail
sudo nmap -sV --version-all -p 443 --script "ssl-cert,ssl-enum-ciphers,http-title,http-headers" <target>

# IPv6 (no sweeping; enumerate from neighbors/multicast/DNS)
sudo nmap -6 --script targets-ipv6-multicast-echo,targets-ipv6-multicast-slaac -e <iface>
sudo nmap -6 -sS -sV -n -Pn -iL v6_hosts.txt
```

## Flag reference

| Purpose | Flags |
|---|---|
| Discovery control | `-sn` (no port scan), `-Pn` (treat all as up), `-PE/-PP/-PM` (ICMP echo/timestamp/mask), `-PS<ports>` / `-PA<ports>` / `-PU<ports>`, `-PR` (ARP) |
| Scan types | `-sS` SYN, `-sT` connect, `-sU` UDP, `-sA` ACK, `-sN/-sF/-sX` NULL/FIN/Xmas, `-sO` IP protocol, `-sI <zombie>` idle |
| Ports | `-p-`, `-p 22,80,8000-8100`, `-p U:53,161,T:22`, `--top-ports N`, `-F` (top 100) |
| Detection | `-sV` (`--version-intensity 0-9`, default 7; `--version-light`=2; `--version-all`=9), `-O` (`--osscan-limit`, `--osscan-guess`), `-A` = `-O -sV -sC --traceroute` |
| NSE | `-sC` (= `--script=default`), `--script <name|category|expr>`, `--script-args`, `--script-help <name>` |
| Performance | `-T0..5`, `--min-rate`/`--max-rate`, `--max-retries`, `--host-timeout`, `--min-hostgroup`, `--max-rtt-timeout`, `--defeat-rst-ratelimit` |
| DNS | `-n` (never), `-R` (always), `--dns-servers` |
| Output | `-oA <base>` (always), `-oX`, `-oG`, `--open`, `--reason`, `-v`, `--packet-trace`, `--resume <file>` |

## Getting accurate results

- **`-Pn` trade-off:** required when hosts drop discovery probes, but on sparse ranges it makes Nmap port-scan every dead address. Do discovery as its own step with wide probes, then scan the live list with `-Pn`.
- **OS detection** needs at least one open and one closed TCP port to be reliable. Treat a guess with caveats shown in output ("no exact matches", "test conditions non-ideal") as a hint, and corroborate with service banners, TTL, and MAC OUI.
- **UDP is slow by design.** Closed ports answer with ICMP unreachable, which hosts rate-limit (Linux: roughly one per second). `open|filtered` means no answer; `-sV` sends protocol-specific payloads that turn many of those into definite `open`.
- **Version detection is the expensive phase.** Scope it to ports found open; lower intensity for breadth, raise for one stubborn service.
- **Timing:** `-T4` is fine on reliable wired networks. Prefer explicit `--min-rate`/`--max-retries` for predictability. If results change between runs, the scan is too fast for the path or a rate limiter is engaged; slow down and compare with `ndiff a.xml b.xml`.
- **Scanning through NAT/stateful firewalls or over VPN:** high rates exhaust session tables and produce false `filtered`. Cap the rate.
- **Middleboxes that answer for everything** (SYN proxies, some load balancers, IPS in reject mode) show every port `open` or every port `closed`. Check `--reason` TTLs: replies with a TTL inconsistent with the host's other replies came from an intermediate device.
- **Large ranges:** use a stateless scanner (masscan, zmap, naabu) for port discovery, then feed `host:port` hits to `nmap -sV -sC -p <ports>`.

## NSE

Categories: `auth, broadcast, brute, default, discovery, dos, exploit, external, fuzzer, intrusive, malware, safe, version, vuln`.

- `default` is what `-sC` runs; mostly safe, but not guaranteed non-intrusive.
- Select with boolean expressions: `--script "default and safe"`, `--script "smb-* and not brute"`, `--script "vuln and not dos"`.
- `brute`, `dos`, `exploit`, `fuzzer`, `intrusive` can lock accounts or crash services. Do not include on production without explicit agreement.
- `external` scripts send target data to third parties.

Useful infrastructure scripts: `ssl-cert`, `ssl-enum-ciphers`, `ssh2-enum-algos`, `ssh-hostkey`, `smb-protocols`, `smb2-security-mode`, `smb-os-discovery`, `snmp-sysdescr`, `snmp-interfaces`, `dns-recursion`, `dns-nsid`, `ntp-info`, `rdp-ntlm-info`, `rdp-enum-encryption`, `http-title`, `http-server-header`, `nbstat`, `broadcast-dhcp-discover`, `lltd-discovery`. Script sets vary by Nmap version: verify names with `nmap --script-help "<pattern>"` or `ls /usr/share/nmap/scripts/` before recommending one.

## Risk notes

- Embedded, OT/ICS, medical, and old printer/VoIP stacks can hang or reboot on `-sV`, `-O`, or NSE probes. For those segments: discovery only, or a slow SYN scan of a short port list, after agreement with the owner.
- `-A` and `-sC` are noisy and trivially detected; that is fine for internal inventory, relevant for pentest stealth requirements.
- Record the exact command line, source IP, and time window so SOC alerts can be reconciled against the scan.

## Reading results quickly

```bash
# All open ports per host from grepable output
grep -E 'Ports:' full_tcp.gnmap | sed 's/Ports: /\n  /; s/, /\n  /g' | grep -E 'Host:|/open/'

# host,port,service,version from XML
xmlstarlet sel -t -m '//host/ports/port[state/@state="open"]' \
  -v 'ancestor::host/address[@addrtype="ipv4"]/@addr' -o ',' -v '@portid' -o ',' \
  -v 'service/@name' -o ',' -v 'concat(service/@product," ",service/@version)' -n full_tcp.xml
```
