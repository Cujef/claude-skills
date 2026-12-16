# Routing and Switching

## How a router picks a path

1. **Longest prefix match** wins, always, across all sources.
2. Among equal-length prefixes from different protocols: lowest **administrative distance / preference**.
3. Within one protocol: that protocol's **metric / best-path algorithm**.
4. Equal results: **ECMP**, hashed per flow.
5. Policy-based routing, VRF selection, and NAT ordering can override or precede the table lookup.

The RIB is what protocols offered; the FIB (CEF, PFE, kernel) is what forwards. When they disagree, trust the FIB and find out why.

| Source | Cisco AD | Junos preference |
|---|---|---|
| Connected | 0 | 0 |
| Static | 1 | 5 |
| eBGP | 20 | 170 |
| EIGRP internal | 90 | - |
| OSPF internal | 110 | 10 |
| IS-IS | 115 | 15 (L1) / 18 (L2) |
| RIP | 120 | 100 |
| OSPF external | 110 | 150 |
| iBGP | 200 | 170 |

## First commands

| Question | IOS-XE / EOS | NX-OS | Junos | FRR / Linux |
|---|---|---|---|---|
| Route to X | `show ip route X` | `show ip route X` | `show route X` | `show ip route X` / `ip route get X` |
| Forwarding entry | `show ip cef X detail` | `show forwarding route X` | `show route forwarding-table destination X` | `ip route get X` |
| ARP / ND | `show ip arp` / `show ipv6 neighbors` | same | `show arp` / `show ipv6 neighbors` | `ip neigh` |
| MAC table | `show mac address-table` | same | `show ethernet-switching table` | `bridge fdb show` |
| Interface errors | `show interfaces X` | same | `show interfaces X extensive` | `ip -s link show X` / `ethtool -S X` |
| BGP summary | `show bgp ipv4 unicast summary` | `show bgp ipv4 unicast summary` | `show bgp summary` | `show bgp summary` |
| BGP path detail | `show bgp ipv4 unicast X` | same | `show route X detail` | `show bgp ipv4 unicast X` |
| Sent / received routes | `show bgp ipv4 unicast neighbors N advertised-routes` / `received-routes` | same | `show route advertising-protocol bgp N` / `receive-protocol bgp N` | same as IOS |
| OSPF neighbors | `show ip ospf neighbor` | same | `show ospf neighbor` | `show ip ospf neighbor` |

Syntax varies by release; if a command is rejected, use `?` completion rather than guessing. Linux extras: `ip rule` (policy routing), `ip route show table all`, `ip vrf`, `nstat -az`, `conntrack -L`, `nft list ruleset`, `sysctl net.ipv4.conf.all.rp_filter`.

## BGP

Session states: Idle -> Connect -> Active -> OpenSent -> OpenConfirm -> Established. A neighbor showing a state name instead of a prefix count is not up.

| Symptom | Check |
|---|---|
| Stuck Idle/Active | Reachability to the peer address *from the configured source* (`update-source`), TCP 179 permitted both ways, peer configured for your address/AS |
| eBGP between loopbacks fails | `ebgp-multihop` / TTL, or GTSM (`ttl-security`) mismatch |
| Flaps on OPEN | AS number, authentication (MD5/TCP-AO), capability or address-family mismatch; read the NOTIFICATION code in the log |
| Established, zero prefixes | Inbound policy; on modern defaults eBGP requires explicit policy (RFC 8212); address family not activated |
| Route received, not installed | Next hop unreachable (iBGP without `next-hop-self` or IGP route), loses on AD to another protocol, RPKI invalid dropped |
| Route not advertised | Not best; iBGP-learned routes are not re-advertised to iBGP peers without route reflection; outbound policy; missing `network`/redistribution match |
| Periodic resets | Hold timer expiry from CPU/congestion/MTU (large UPDATEs dropped: check path MTU and TCP MSS), max-prefix limit |

Best-path order (Cisco-style; Junos differs in early steps and has no weight):
1. Highest weight (local to router)
2. Highest LOCAL_PREF
3. Locally originated
4. Shortest AS_PATH
5. Lowest origin (IGP < EGP < incomplete)
6. Lowest MED (compared only between paths from the same neighbor AS by default)
7. eBGP over iBGP
8. Lowest IGP metric to next hop
9. Oldest eBGP path, then lowest router ID, shortest cluster list, lowest neighbor address

Traffic engineering: outbound with LOCAL_PREF; inbound with more-specifics, AS-path prepending, MED (same-AS only), and provider communities. Inbound control is always a request, not a guarantee.

Hygiene: explicit import/export policy on every eBGP session; prefix-lists for customers; max-prefix limits; bogon and own-prefix filters inbound; RPKI ROAs published and origin validation enabled; GTSM; session authentication; BFD for fast failure detection; graceful shutdown community (65535:0) for maintenance. A route leak is nearly always a missing export filter.

Verify external view with looking glasses, route collectors (RIPE RIS, RouteViews), and RPKI validators rather than assuming upstream accepted an announcement.

## OSPF

Adjacency requirements: same area ID and type (stub/NSSA flags), same subnet and mask (broadcast networks), hello and dead timers, authentication, compatible network types, matching MTU, unique router IDs.

| Stuck in | Usual cause |
|---|---|
| Down / no hellos | Interface not in OSPF, passive, ACL blocking protocol 89 or 224.0.0.5/6, L2 problem |
| Init | One-way: neighbor does not see your hellos (ACL, unidirectional link, auth mismatch) |
| 2-Way | Normal between two non-DR/BDR routers on a broadcast segment; a fault only if neither is DR (all priority 0) |
| ExStart / Exchange | MTU mismatch (most common), duplicate router ID |
| Loading | Corrupt or filtered LSAs, MTU on large LSAs |
| Full then flapping | Dead timer expiry: congestion, CPU, lossy link, unstable interface |

LSA types: 1 router, 2 network (DR), 3 summary (ABR), 4 ASBR summary, 5 external, 7 NSSA external. Route preference: intra-area > inter-area > E1 > E2, regardless of metric. Cost derives from reference bandwidth; set the reference consistently domain-wide or 10G and 100G links look identical. Summarize at ABRs/ASBRs only, with a discard route.

## Asymmetry, state, and NAT

- Asymmetric routing is normal on the internet and harmless to stateless forwarding. It breaks **stateful firewalls, NAT, and strict uRPF**, which need both directions on the same device. Symptoms: SYN-ACK never reaches the client, or sessions die after the initial packets.
- Diagnose by tracing both directions independently, and by checking each firewall's session table for the flow.
- Fixes: make routing symmetric (metrics, LOCAL_PREF, PBR), cluster/sync state between firewalls, or source-NAT at the device so return traffic must come back to it.
- NAT troubleshooting needs the pre- and post-translation tuple. Know the platform's order of operations (routing vs. NAT vs. ACL), and whether ACLs match real or translated addresses. Check for overlapping proxy-ARP, port exhaustion on PAT pools, and hairpin/U-turn requirements for internal clients using a public address.
- ECMP and LAG hash per flow. A problem affecting "some connections" between the same hosts often maps to one member path: test with varied source ports, and inspect per-member counters.

## Reading traceroute and mtr

- Run with the real protocol: `traceroute -T -p 443 <dst>`, `mtr -T -P 443 <dst>`, `mtr -u`. ICMP and UDP probes are frequently treated differently from the application's traffic.
- Loss or latency at one middle hop that does not continue to later hops is the router rate-limiting its own ICMP replies. Real problems persist from the faulty hop to the destination.
- `* * *` hops are routers that do not reply; not a fault if later hops respond.
- The path shown is the forward path only. The reverse path can differ and each reply returns by its own route. Get a traceroute from the far end too.
- MPLS cores may hide hops or show label-switched hops with odd latency; private or bogon addresses mid-path are common and benign.
- Latency rise without loss at a geographic boundary is distance. Use it to sanity-check routing (unexpected detours), not as a fault by itself.

## MTU and tunnels

Overlay MTU = underlay MTU minus encapsulation overhead (see `packet-analysis.md` for values). Rules:
- Raise the underlay (jumbo) where you control it; otherwise set tunnel interface MTU explicitly and clamp TCP MSS.
- Never filter ICMP type 3 code 4 or ICMPv6 type 2 (packet too big); IPv6 routers do not fragment at all.
- MTU must match on both ends of an L2 link and across an IGP adjacency. Mismatch shows up as OSPF ExStart, BGP stuck after OPEN with large tables, or "small pings work".
- For IPsec: check SA lifetimes, proposal mismatch, NAT-T (UDP 4500), DPD, and that interesting-traffic selectors mirror exactly on both peers.

## Layer 2

| Symptom | Likely cause |
|---|---|
| Host reaches its own subnet, not the gateway | Wrong VLAN, trunk not carrying the VLAN, native VLAN mismatch |
| Intermittent loss, rising CRC/FCS/input errors | Optic, cable, or duplex mismatch (late collisions on half-duplex side) |
| MAC flapping between ports | Loop, duplicate MAC, or misconfigured LAG/MLAG; check STP topology change counters |
| Broadcast storm, CPU high | Loop; BPDU guard/filter misuse; storm control absent |
| LAG member not bundling | LACP mode/rate mismatch, speed/duplex/VLAN inconsistency across members |
| Gateway failover causes outage | FHRP (HSRP/VRRP) timers, preempt, tracking; hosts or firewalls holding stale ARP |
| Duplicate IP | ARP table shows changing MAC for one IP; capture gratuitous ARP |
| New port slow to forward | STP listening/learning on an edge port lacking portfast/edge |

Protect the edge: BPDU guard and edge ports, DHCP snooping, dynamic ARP inspection, IP source guard, port security or 802.1X, storm control, disabled DTP, unused native VLAN.

## Change discipline

Pre-check (capture current state: routes, neighbors, counters) -> change in the smallest unit -> verify the same outputs -> rollback path ready before starting. Use `commit confirmed <minutes>` (Junos), `configure replace` / archive with `reload in` (IOS), `configure session` (EOS/NX-OS), config checkpoints. Avoid `debug all`, unconditional debugs on busy boxes, hard `clear ip bgp *` (use soft/route-refresh), and remote changes to the interface or ACL carrying your own management session without a timed rollback.
