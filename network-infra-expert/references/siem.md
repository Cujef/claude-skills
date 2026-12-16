# SIEM for Network Telemetry

## Pipeline thinking

Collect -> parse -> normalize -> enrich -> detect -> triage -> tune. When a detection misbehaves, find which stage is wrong before touching the query.

- **Collection:** confirm the source is actually arriving, at expected volume, with correct timestamps and time zone. Ingestion delay and clock skew silently break correlation windows. Alert on a source going quiet.
- **Parsing/normalization:** map to the platform schema so one rule covers every vendor. Splunk CIM (`Network_Traffic`, `Network_Resolution`, `Web`, `Intrusion_Detection`), Elastic ECS (`source.ip`, `destination.port`, `dns.question.name`, `network.bytes`), Microsoft ASIM (`_Im_NetworkSession`, `_Im_Dns`, `_Im_WebSession`), OCSF. A rule written against raw vendor fields is technical debt.
- **Enrichment:** asset/owner/criticality, identity (DHCP lease and VPN/NAC session to map IP -> host -> user *at event time*), internal vs. external, GeoIP/ASN, threat intel, first-seen/prevalence.
- **NAT awareness:** know which side of NAT each log was written on, and keep the translation logs. Without them, an external IP cannot be tied to an internal host.

## Network log sources and what each answers

| Source | Answers | Blind spots |
|---|---|---|
| Firewall traffic logs | Allowed/denied 5-tuple, NAT, bytes, rule hit, app-ID | Intra-segment traffic; often session-end only |
| NetFlow/IPFIX/sFlow, cloud flow logs | Who talked to whom, volume, timing | No payload; sampling hides small flows |
| Zeek / Suricata | Protocol metadata, file hashes, TLS fingerprints, IDS alerts | Only where sensors are tapped; encrypted payloads |
| DNS resolver logs | Intent to connect, tunneling, DGA | Hard-coded IPs, DoH bypass |
| Proxy / secure web gateway | URL, user, user-agent, category, bytes | Non-proxied traffic |
| DHCP, NAC, RADIUS, VPN | IP-to-device/user binding, new devices, posture | Static addressing |
| Router/switch syslog, SNMP traps | Link flaps, routing adjacency changes, config changes, port security | Chatty; needs filtering |
| Load balancer / WAF | Client IP behind NAT, request-level detail | Internal east-west |
| Endpoint network events (Sysmon 3/22, EDR) | The *process* behind a connection | Unmanaged devices |
| AAA / TACACS+ command accounting | Who changed network device config | Local-account bypass |

A detection strategy that only has perimeter firewall logs cannot see lateral movement; say so when coverage is the real gap.

## Writing detections

1. **State the behavior**, not the indicator: "one internal host connects to many internal hosts on an admin port in a short window". Map to ATT&CK where applicable.
2. **Name the data source and required fields.** Confirm they are populated before writing logic.
3. **Baseline first.** Run the aggregation over 7-30 days without a threshold, look at the distribution, then set the threshold. Scanners, monitoring, backup, patching, and domain controllers are the standard outliers.
4. **Prefer allowlists as lookups/watchlists** (maintained, reviewable) over hard-coded exclusions in the query.
5. **Give the analyst context in the output:** entities, counts, first/last seen, sample values, and a pivot query.
6. **Test with a positive case** (replayed pcap, authorized scan, atomic test) and record expected false positives.
7. **Tune by precision.** Track alert volume and true-positive rate per rule; disable or convert to a hunting query anything analysts routinely close without action. Use risk-based aggregation (several weak signals on one entity) instead of alerting on each weak signal.
8. **Performance:** filter on indexed fields and time first, aggregate early, avoid leading wildcards and unanchored regex, use accelerated data models / summary indexes / materialized views for wide lookbacks.

Detection-as-code: rules in version control, peer review, CI syntax validation, test data, staged deployment, an owner per rule.

## Query templates

Adjust index/table and field names to the environment; these use CIM, ASIM, and ECS conventions.

### Splunk SPL

```spl
| tstats summariesonly=true dc(All_Traffic.dest_ip) as dest_hosts dc(All_Traffic.dest_port) as dest_ports count
    from datamodel=Network_Traffic
    where All_Traffic.src_ip IN (10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16)
    by All_Traffic.src_ip _time span=5m
| rename All_Traffic.* as *
| where dest_hosts > 50 OR dest_ports > 100
| lookup scanner_allowlist ip as src_ip OUTPUT reason
| where isnull(reason)
```
Horizontal (many hosts) or vertical (many ports) scan from an internal source. T1046.

```spl
index=netfw action=allowed NOT dest_ip IN (10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16)
| sort 0 src_ip dest_ip dest_port _time
| streamstats current=f last(_time) as prev_time by src_ip dest_ip dest_port
| eval delta = _time - prev_time
| stats count avg(delta) as avg_s stdev(delta) as sd_s sum(bytes_out) as bytes_out by src_ip dest_ip dest_port
| where count >= 20 AND avg_s >= 30 AND (sd_s / avg_s) < 0.1
| sort - count
```
Beaconing: regular interval, low jitter. Run over 12-24 h. Expect NTP, update checks, telemetry agents, and monitoring; allowlist by destination. Jittered implants need a wider ratio or a histogram approach. T1071.

```spl
| tstats summariesonly=true count from datamodel=Network_Resolution by DNS.src DNS.query _time span=10m
| rename DNS.* as *
| eval list="mozilla" | `ut_parse(query, list)`
| stats sum(count) as queries dc(query) as uniq_names avg(eval(len(query))) as avg_len by src ut_domain _time
| where uniq_names > 200 AND avg_len > 40
```
DNS tunneling candidate per client and registered domain. Requires the URL Toolbox app for `ut_parse` (Public Suffix List aware); allowlist CDNs and reputation-lookup services. T1071.004.

```spl
index=netops sourcetype=cisco:ios ("%BGP-5-ADJCHANGE" OR "%OSPF-5-ADJCHG" OR "%LINEPROTO-5-UPDOWN")
| rex "%(?<facility>[A-Z_]+)-(?<sev>\d)-(?<mnemonic>[A-Z_]+)"
| bin _time span=10m
| stats count values(mnemonic) as events by host _time
| where count >= 6
```
Flapping adjacency or link: operational, but also the first sign of a failing optic, a DoS on the control plane, or an unauthorized change.

### KQL (Microsoft Sentinel)

```kql
_Im_NetworkSession(starttime=ago(1h), dstportnumber=445)
| where ipv4_is_private(SrcIpAddr) and ipv4_is_private(DstIpAddr)
| summarize Targets = dcount(DstIpAddr), Sample = make_set(DstIpAddr, 10),
            FirstSeen = min(TimeGenerated), LastSeen = max(TimeGenerated)
    by SrcIpAddr, bin(TimeGenerated, 10m)
| where Targets > 30
```
SMB fan-out from one internal host. Exclude vulnerability scanners, file-server backup, software distribution. T1021.002 / T1046.

```kql
_Im_Dns(starttime=ago(1h))
| where isnotempty(DnsQuery)
| extend Labels = split(DnsQuery, ".")
| extend Parent = strcat(tostring(Labels[-2]), ".", tostring(Labels[-1]))   // naive; replace with a PSL-aware function
| summarize Queries = count(), UniqueNames = dcount(DnsQuery), AvgLen = avg(strlen(DnsQuery)),
            Types = make_set(DnsQueryTypeName, 5)
    by SrcIpAddr, Parent, bin(TimeGenerated, 10m)
| where UniqueNames > 200 and AvgLen > 40
```
DNS tunneling candidate. CDNs, antivirus reputation lookups, and some telemetry services look the same: allowlist parents. T1071.004 / T1048.

```kql
let lookback = 14d;
let known = _Im_NetworkSession(starttime=ago(lookback), endtime=ago(1d))
    | where NetworkDirection == "Outbound" | distinct SrcIpAddr, DstPortNumber;
_Im_NetworkSession(starttime=ago(1d))
| where NetworkDirection == "Outbound" and DvcAction == "Allow"
| join kind=leftanti known on SrcIpAddr, DstPortNumber
| summarize Bytes = sum(SrcBytes), Dests = dcount(DstIpAddr) by SrcIpAddr, DstPortNumber
| order by Bytes desc
```
First-seen outbound port per host. A hunting query; too noisy to alert on directly.

### Elastic ES|QL

```esql
FROM logs-*
| WHERE @timestamp > NOW() - 1 hour AND dns.response_code == "NXDOMAIN"
| STATS nx = COUNT(*), names = COUNT_DISTINCT(dns.question.name), tlds = COUNT_DISTINCT(dns.question.top_level_domain) BY source.ip
| WHERE nx > 200 AND names > 150
| SORT nx DESC
```
DGA-like NXDOMAIN burst. Expect misconfigured search domains and broken applications. T1568.002.

```esql
FROM logs-*
| WHERE @timestamp > NOW() - 24 hours AND event.category == "network" AND network.direction == "outbound"
| STATS out_bytes = SUM(source.bytes), sessions = COUNT(*) BY source.ip, destination.ip
| WHERE out_bytes > 1073741824
| SORT out_bytes DESC
```
Large outbound transfer per pair (over 1 GiB). Add ASN enrichment and exclude sanctioned backup/cloud storage. T1048 / T1567.

### Sigma (portable)

```yaml
title: Internal Admin-Port Connection (Base Event)
name: internal_admin_port_conn
status: experimental
logsource:
  category: firewall
detection:
  selection:
    dst_port:
      - 22
      - 445
      - 3389
      - 5985
    src_ip|cidr:
      - 10.0.0.0/8
      - 172.16.0.0/12
      - 192.168.0.0/16
  condition: selection
level: informational
---
title: Internal Host Sweeping Admin Ports
status: experimental
correlation:
  type: value_count
  rules:
    - internal_admin_port_conn
  group-by:
    - src_ip
  timespan: 5m
  condition:
    field: dst_ip
    gte: 50
falsepositives:
  - Vulnerability scanners, configuration management, jump hosts
level: medium
tags:
  - attack.discovery
  - attack.t1046
```
Convert with `sigma convert -t <backend> -p <pipeline> rule.yml`. Correlation rule support depends on the backend; verify the generated query.

## Detection ideas by behavior

| Behavior | Signal | Source |
|---|---|---|
| Scanning / discovery | High distinct dest IP or port count; many `S0`/`REJ`/denied | Firewall, flow, Zeek conn |
| Lateral movement | New internal admin-protocol pairs (SMB, RDP, WinRM, SSH); workstation-to-workstation | Flow, Zeek, EDR |
| C2 beaconing | Periodicity, low jitter, consistent byte sizes, rare destination, rare JA3/JA4 | Proxy, flow, Zeek ssl |
| Exfiltration | Outbound byte ratio anomalies, new destinations with large uploads, DNS/ICMP volume | Flow, proxy, DNS |
| Resolver/proxy bypass | Direct external 53/853, known DoH hosts, direct 80/443 from proxied segments | Firewall |
| Rogue device | New MAC/OUI, DHCP fingerprint mismatch for a known hostname, NAC failure, second DHCP server | DHCP, NAC, switch syslog |
| L2 attacks | ARP inspection / DHCP snooping violations, port-security, BPDU guard, MAC flaps | Switch syslog |
| Routing tampering | Unexpected BGP/OSPF adjacency change, new prefix origin, max-prefix hit | Router syslog, BGP monitoring |
| Device config change | Config-change syslog outside a change window; TACACS+ accounting by unexpected user/source | AAA, syslog |
| Remote access abuse | VPN logon from new country/ASN, impossible travel, concurrent sessions | VPN, IdP |

## Triage of a network alert

1. Identify both endpoints at event time (DHCP/NAC/VPN binding, NAT translation, asset record).
2. Establish prevalence: how many hosts talk to this destination, since when.
3. Pull the surrounding session data: DNS lookup that preceded it, TLS SNI/certificate, bytes each way, duration, `conn_state`.
4. Find the process if an endpoint source exists.
5. Decide: benign-explained (document and tune), suspicious (contain and escalate), or unknown (collect a targeted capture).
