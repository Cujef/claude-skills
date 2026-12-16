# Packet Inspection

## Capture strategy

Decide before capturing: **where**, **what filter**, **how long**, **how much of each packet**.

- **Where:** as close to each endpoint as possible, and on both sides of any device suspected of dropping, rewriting, or delaying. A single-sided capture cannot distinguish "never sent" from "lost in transit".
- **TAP vs SPAN:** SPAN/mirror ports can drop under load, reorder, and omit errored frames; timestamps are the capture host's. Fine for functional debugging, weak for loss/latency measurement. Use a TAP or on-box capture (EPC on IOS-XE, `monitor capture`; `ethanalyzer` for NX-OS control plane; Junos `monitor traffic` for RE traffic only; firewall-native capture on both ingress and egress stages) when precision matters.
- **Host captures and offload:** with TSO/GSO/GRO/LRO the capture sees pre-segmentation or post-coalescing data, so segments larger than MTU and bad transmit checksums are artifacts. Disable temporarily if exact wire framing matters: `ethtool -K <iface> tso off gso off gro off`.
- **Filter at capture time** to keep files small and limit sensitive data; never rely on display filters to compensate for a capture that dropped packets (check "packets dropped by kernel").
- **VLAN/tunnel encapsulation** shifts header offsets. A filter of `host 10.1.1.1` will not match inside 802.1Q unless written as `vlan and host 10.1.1.1`.

## tcpdump

```bash
# Baseline: no name resolution, full packets, write to file
sudo tcpdump -i <iface> -nn -s 0 -w /tmp/cap.pcap 'host 10.1.1.10 and tcp port 443'

# Ring buffer: 10 files of 100 MB, for intermittent problems
sudo tcpdump -i <iface> -nn -s 0 -C 100 -W 10 -w /tmp/ring.pcap '<filter>'

# Headers only (privacy / volume): 96 bytes covers Eth+IP+TCP with options
sudo tcpdump -i <iface> -nn -s 96 -w /tmp/hdr.pcap '<filter>'

# Live read with link-layer headers and absolute sequence numbers
sudo tcpdump -i <iface> -nn -e -S -tttt '<filter>'

# Any interface (Linux cooked capture; loses real L2 header)
sudo tcpdump -i any -nn '<filter>'
```

### BPF capture filters

| Goal | Filter |
|---|---|
| One conversation | `host A and host B and tcp port 443` |
| Subnet, excluding SSH noise | `net 10.1.0.0/16 and not tcp port 22` |
| SYN only (new connection attempts) | `tcp[tcpflags] & (tcp-syn\|tcp-ack) == tcp-syn` |
| SYN-ACK only | `tcp[tcpflags] & (tcp-syn\|tcp-ack) == (tcp-syn\|tcp-ack)` |
| Any RST | `tcp[tcpflags] & tcp-rst != 0` |
| ICMP unreachable / frag-needed | `icmp[icmptype] == icmp-unreach` / `icmp[icmptype] == 3 and icmp[icmpcode] == 4` |
| IP fragments | `ip[6:2] & 0x3fff != 0` |
| DNS incl. TCP | `port 53` |
| DHCP | `udp port 67 or udp port 68` |
| ARP for one IP | `arp host 10.1.1.1` |
| Inside a VLAN tag | `vlan <id> and <rest of filter>` |
| Non-unicast noise | `broadcast or multicast` |
| IPv6 neighbor discovery | `icmp6 and (ip6[40] >= 133 and ip6[40] <= 137)` |

Notes: `tcp[...]` indexing historically applies to IPv4 only; for IPv6 use `ip6 and tcp port X` and filter flags in the display stage. Quote filters in the shell.

## tshark / Wireshark

```bash
# Conversations and top talkers
tshark -r cap.pcap -q -z conv,tcp
tshark -r cap.pcap -q -z endpoints,ip

# Expert summary: retransmissions, resets, zero windows in one view
tshark -r cap.pcap -q -z expert

# Throughput / retransmits over time (1 s buckets)
tshark -r cap.pcap -q -z io,stat,1,"COUNT(tcp.analysis.retransmission) tcp.analysis.retransmission"

# Field extraction to CSV
tshark -r cap.pcap -Y 'dns.flags.response == 1' -T fields -E separator=, \
  -e frame.time_relative -e ip.src -e dns.qry.name -e dns.flags.rcode -e dns.time

# TLS client hellos: who is talking to what
tshark -r cap.pcap -Y 'tls.handshake.type == 1' -T fields \
  -e ip.src -e ip.dst -e tls.handshake.extensions_server_name -e tls.handshake.ja3

# Follow one stream
tshark -r cap.pcap -q -z follow,tcp,ascii,<stream index>

# Decrypt TLS with a key log (client run with SSLKEYLOGFILE set)
tshark -r cap.pcap -o tls.keylog_file:keys.log -Y http2
```

### Display filters that find problems

| Looking for | Filter |
|---|---|
| Connection attempts | `tcp.flags.syn == 1 && tcp.flags.ack == 0` |
| Unanswered SYNs | `tcp.analysis.retransmission && tcp.flags.syn == 1` |
| All loss indicators | `tcp.analysis.retransmission \|\| tcp.analysis.fast_retransmission \|\| tcp.analysis.lost_segment \|\| tcp.analysis.duplicate_ack` |
| Receiver stalls | `tcp.analysis.zero_window \|\| tcp.analysis.window_full` |
| Resets | `tcp.flags.reset == 1` |
| Handshake RTT | `tcp.analysis.initial_rtt` (add as column) |
| Slow server responses | `http.time > 1` or `dns.time > 0.5` |
| Gaps inside a stream | `tcp.time_delta > 1` (enable "Calculate conversation timestamps") |
| DNS failures | `dns.flags.rcode != 0` |
| TLS alerts | `tls.alert_message` |
| MTU evidence | `icmp.type == 3 && icmp.code == 4` or `icmpv6.type == 2` |
| One stream | `tcp.stream eq N` |
| Duplicate IP / ARP conflicts | `arp.duplicate-address-detected` |
| Gratuitous ARP | `arp.isgratuitous == 1` |

Field names change across Wireshark versions (for example `ssl.*` became `tls.*`). If a filter is rejected, check with `tshark -G fields | grep <term>`.

## Reading TCP

Read in this order: handshake, first data exchange, pattern in the middle, teardown.

**Handshake** gives you: reachability, RTT at the capture point (SYN to SYN-ACK when capturing client-side), MSS each side will accept, window scaling, SACK, timestamps. Options stripped or MSS altered between two capture points means a middlebox rewrote them.

**Where is the delay?** Capturing at the client: time between request and the ACK of it is network RTT; time between that ACK and the first response byte is server think time. A long gap before the *client* sends its next request is client think time. This single distinction resolves most "network is slow" disputes.

**Loss vs. reordering vs. capture artifact:**
- Retransmission after an RTO-length gap with no dup ACKs: tail loss or black hole.
- Three dup ACKs then fast retransmit: mid-stream loss.
- "Out-of-order" with tiny time deltas and no retransmit: path reordering (ECMP/LAG per-packet, or capture on a multi-queue NIC).
- "TCP ACKed unseen segment" / "previous segment not captured": the *capture* missed packets; do not blame the network.
- "Spurious retransmission": the original arrived; ACKs were lost or delayed on the return path.

**Resets:** note who sent it, at what point, and its TTL and IP ID relative to that host's other packets. A RST whose TTL differs from the host's normal TTL was injected by a middlebox (firewall, IPS, load balancer). RST in reply to SYN = closed port or reject rule. RST right after ClientHello = SNI/TLS policy block. RST after idle = state timeout.

**MTU / MSS:** symptoms are handshake success followed by a stall on the first full-size segment, often only in one direction. Confirm:

```bash
ping -M do -s 1472 <dst>        # Linux, 1500 path. Step down until it passes.
ping -D -s 1472 <dst>           # macOS/BSD
ping -f -l 1472 <dst>           # Windows
tracepath <dst>                 # reports PMTU per hop
```
Overheads to subtract from 1500: GRE 24, VXLAN 50, IPsec ESP tunnel roughly 50-73 depending on cipher and NAT-T, WireGuard 60 (IPv4) / 80 (IPv6), PPPoE 8, 802.1Q 4 (L2). Fix by raising underlay MTU, or clamp MSS at the tunnel edge (`ip tcp adjust-mss`, `iptables ... -j TCPMSS --clamp-mss-to-pmtu`); clamping does not help UDP/QUIC.

## TLS without decryption

- ClientHello: SNI, ALPN, offered versions and cipher suites; fingerprint with JA3/JA4. ServerHello: chosen version/cipher (JA3S/JA4S).
- TLS 1.2: certificate visible in clear. TLS 1.3: certificate encrypted; only SNI (unless ECH) and handshake shape visible.
- Failure reading: fatal alert `handshake_failure` (no common cipher/version), `unknown_ca` / `bad_certificate` (trust), `certificate_required` (mTLS), `protocol_version`. An alert from the client after the server's certificate means the client rejected it.
- QUIC (UDP 443): initial packets are decryptable by Wireshark using the connection ID, which exposes the ClientHello/SNI.

## Zeek and Suricata

Zeek `conn.log` `conn_state` is the fastest triage field for bulk traffic:

| State | Meaning |
|---|---|
| `S0` | SYN seen, no reply (dropped/filtered, or scan) |
| `REJ` | SYN answered with RST |
| `S1` | Established, not terminated in the log window |
| `SF` | Normal establish and finish |
| `RSTO` / `RSTR` | Established, then originator / responder reset |
| `SH` / `SHR` | Half-open: SYN+FIN from originator / SYN-ACK+FIN from responder, no completion |
| `OTH` | Midstream traffic, no handshake seen (asymmetric capture is the usual cause) |

Many `OTH` or one-sided byte counts mean the sensor sees only one direction: fix the tap before trusting any analysis. Other logs: `dns.log` (query, rcode, answers, TTLs), `ssl.log` (server_name, version, validation_status, ja3/ja4 with packages), `http.log`, `files.log`, `x509.log`, `dhcp.log`, `notice.log`, `weird.log` (protocol anomalies; good evidence of middlebox interference), `software.log`, `known_hosts`/`known_services`.

```bash
# Run Zeek on a pcap, then query
zeek -C -r cap.pcap
zeek-cut id.orig_h id.resp_h id.resp_p conn_state duration orig_bytes resp_bytes < conn.log | sort | uniq -c | sort -rn | head

# Suricata offline, then pull alerts
suricata -r cap.pcap -l out/ -k none
jq -c 'select(.event_type=="alert") | [.timestamp,.src_ip,.dest_ip,.dest_port,.alert.signature]' out/eve.json
```
`-C` / `-k none` ignore checksum errors, required for offloaded host captures.

## Handling captures

- Sanitize before sharing: `editcap` to trim time ranges, `tcprewrite`/TraceWrangler to anonymize addresses, snaplen to strip payloads.
- Split large files: `editcap -c 1000000 big.pcap part.pcap`; merge two-sided captures: `mergecap -w both.pcap a.pcap b.pcap` (clocks must be synchronized, or state the offset).
- Always report capture point, interface, filter, and clock source alongside conclusions.
