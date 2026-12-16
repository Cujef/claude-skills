# DNS

## Resolution path

Application -> stub resolver (`/etc/resolv.conf`, `nsswitch.conf`, systemd-resolved, Windows DNS Client incl. NRPT) -> recursive resolver (cache, forwarders, views, filtering) -> root -> TLD -> authoritative. Diagnose by testing each stage directly and finding the first one that gives a wrong answer.

```bash
# What the OS resolver does (honors hosts file, search domains, nsswitch)
getent hosts <name>
resolvectl query <name> ; resolvectl status          # systemd-resolved
Resolve-DnsName <name> -Type A ; Get-DnsClientNrptPolicy   # Windows

# What a specific recursive resolver says
dig @<resolver> <name> A +noall +answer +comments

# What the authoritative servers say, bypassing all caches
dig +trace <name> A
dig @<auth-ns> <name> A +norecurse

# Compare every authoritative server (serial drift, inconsistent answers)
for ns in $(dig +short NS <zone>); do echo "$ns $(dig @$ns <zone> SOA +short)"; done
```

`dig`, `nslookup`, and `host` query DNS servers directly and ignore the hosts file, search list behavior of the application, and (on systemd systems) per-link DNS routing. When "dig works but the app fails", the difference is in the stub layer.

## Reading a response

| Result | Meaning | Next step |
|---|---|---|
| NOERROR with answers | Success | Check it is the *expected* answer (view, geo, stale) |
| NOERROR, zero answers (NODATA) | Name exists, no record of that type | Wrong type queried, or AAAA missing; check for CNAME |
| NXDOMAIN | Name does not exist in that zone | Typos, search-domain expansion, wrong view, missing record, negative cache |
| SERVFAIL | Resolver could not complete | DNSSEC validation failure, lame delegation, unreachable/timeouts to auth servers |
| REFUSED | Server will not answer you | ACL/recursion not allowed, or server not authoritative for the zone |
| Timeout | No packet came back | Firewall, UDP 53 path, server down, response dropped due to size |

Flags: `aa` authoritative, `rd` recursion desired, `ra` recursion available, `ad` DNSSEC-validated, `cd` checking disabled, `tc` truncated (client retries over TCP).

SERVFAIL triage:

```bash
dig @<resolver> <name> +cd          # succeeds with +cd -> DNSSEC validation is the failure
delv @<resolver> <name>             # explains the validation chain
dig <name> +dnssec +multi           # RRSIG inception/expiration, key tags
dig DS <zone> @<parent-ns> ; dig DNSKEY <zone> @<auth-ns>   # DS must match a published KSK
```
Common DNSSEC causes: expired RRSIGs (signer stopped), DS at parent not matching any DNSKEY after a key roll or provider migration, clock skew on a validator, missing NSEC/NSEC3 for negative answers. Extended DNS Errors (EDE, RFC 8914) in the OPT section often name the cause directly.

## Failure patterns

- **Lame delegation:** parent NS set lists servers that do not answer authoritatively for the zone. Compare `dig NS <zone> @<parent-ns>` with `dig NS <zone> @<each child ns>`; every listed server must return `aa`.
- **Glue mismatch:** in-bailiwick nameserver addresses at the registry differ from the zone's own A/AAAA.
- **Negative caching:** NXDOMAIN/NODATA cached for min(SOA TTL, SOA MINIMUM). A record added after a failed lookup stays invisible until then. Lower it before migrations.
- **Stale positive cache:** TTLs are honored per resolver; some clamp minimums. Lower TTLs at least one old-TTL period before a cutover.
- **CNAME rules:** no CNAME at the zone apex and no other record types alongside a CNAME. Use provider ALIAS/ANAME/flattening for the apex. Chains add latency and break when any link fails.
- **Truncation and size:** large answers (DNSSEC, many records, TXT) exceed UDP limits. Path must allow TCP 53 and EDNS. Recommended EDNS buffer is 1232 bytes to avoid fragmentation. Test with `dig +tcp`, `dig +bufsize=1232`, `dig +notcp +ignore`.
- **Search domains and `ndots`:** unqualified or low-dot names are tried against each search suffix first. Kubernetes defaults to `ndots:5`, turning one external lookup into several NXDOMAINs; use a trailing dot or tune `dnsConfig`.
- **Split-horizon:** internal and external views diverge. Always establish which resolver and view the *affected client* uses (VPN clients and per-interface DNS make this non-obvious).
- **Happy Eyeballs / AAAA:** a broken IPv6 path with a published AAAA causes delays, not hard failures. Check `dig AAAA` and v6 reachability.
- **Wildcard records** mask typos and change NXDOMAIN into NOERROR; they do not apply where a more specific name exists.
- **Resolver-side filtering:** RPZ, DNS firewalls, and "protective" public resolvers return NXDOMAIN, NODATA, or sinkhole addresses. Compare against a direct authoritative query.
- **Encrypted DNS bypass:** browsers and apps using DoH (TCP 443) or DoT (TCP 853) ignore the configured enterprise resolver, breaking split-horizon and visibility.

## Records and design

| Type | Notes |
|---|---|
| A / AAAA | Publish AAAA only if the service is reachable over IPv6 end to end |
| CNAME | Alias; exclusive at its name |
| NS / SOA | SOA serial must increase on change for secondaries to transfer; check `REFRESH/RETRY/EXPIRE` |
| MX | Must point to a hostname with A/AAAA, never a CNAME or IP literal. Null MX `0 .` means "accepts no mail" |
| TXT | 255-byte strings, concatenated; multiple strings per record are joined without spaces |
| SRV | `_service._proto.name` -> priority weight port target (AD, SIP, XMPP) |
| PTR | Reverse; mail servers need forward-confirmed reverse DNS |
| CAA | Which CAs may issue; checked up the tree |
| SVCB / HTTPS | Service binding, ALPN hints, ECH keys; HTTPS record works at apex |
| DS / DNSKEY / RRSIG / NSEC(3) | DNSSEC chain |
| TLSA | DANE; requires DNSSEC |

Mail authentication:
- **SPF** (TXT at the domain): one record only; at most 10 DNS-querying mechanisms (`include`, `a`, `mx`, `exists`, `redirect`, `ptr`) or evaluation returns permerror; end with `-all` or `~all`. Check: `dig +short TXT <domain> | grep spf1`.
- **DKIM**: `<selector>._domainkey.<domain>` TXT; 2048-bit keys need split strings.
- **DMARC**: `_dmarc.<domain>` TXT; `p=none|quarantine|reject`, `rua=` reports, alignment (`aspf`, `adkim`). Subdomain policy via `sp=`.
- **MTA-STS** (`_mta-sts` TXT plus HTTPS policy file) and **TLS-RPT** (`_smtp._tls` TXT).
- Non-sending domains: `v=spf1 -all`, DMARC `p=reject`, null MX.

Operational hygiene: at least two authoritative servers on separate networks/ASNs; restrict AXFR/IXFR to secondaries with TSIG; authoritative servers do not offer recursion; recursive resolvers are not open to the internet; monitor SOA serial consistency and RRSIG expiry; remove records pointing at deprovisioned cloud resources.

## DNS as attack surface

| Issue | Check |
|---|---|
| Open zone transfer | `dig AXFR <zone> @<ns>` (authorized testing) |
| Open recursion (amplification) | `dig @<ip> example.com +recurse` from outside; look for `ra` and an answer |
| Dangling CNAME / subdomain takeover | CNAME targets at cloud/SaaS providers that return NXDOMAIN or a provider "unclaimed" page |
| Dangling NS delegation | Delegated subzone whose nameserver domain is expired or unregistered |
| Version/identity leakage | `dig CH TXT version.bind @<ns>`, `+nsid` |
| Cache poisoning exposure | Source-port randomization, 0x20 casing, DNSSEC validation enabled |
| Rebinding | Resolver should block private addresses in answers for public names |
| Wildcard + cookie scope abuse | Review wildcard records and delegated subdomains |

## DNS as a detection source

Telemetry, best to worst: resolver query logs with client IP (dnstap, BIND/Unbound query logging, Windows DNS analytic/debug logs, cloud resolver query logs), Zeek `dns.log`, endpoint events (Sysmon Event ID 22 gives the *process*), firewall/proxy DNS logs. Logs taken upstream of a forwarder show the forwarder as the client; collect at the first resolver hop.

What to look for (see `siem.md` for queries):
- **Tunneling/exfiltration:** many unique subdomains under one registered domain, long labels (max 63) or names, high character entropy, unusual types (TXT, NULL, large CNAME/MX answers), high bytes per query, steady volume from one client.
- **DGA:** bursts of NXDOMAIN from one host for random-looking names across TLDs.
- **Beaconing:** regular-interval lookups of the same name, often with very low TTLs.
- **Fast flux:** one name, many short-lived A records across unrelated ASNs.
- **Newly registered / first-seen domains** for the environment; lookups of dynamic-DNS providers.
- **Resolver bypass:** clients talking to external port 53/853 directly, or to known DoH endpoints.
- **Internal recon:** bulk PTR sweeps, AXFR attempts, SRV enumeration (`_ldap._tcp.dc._msdcs`) from non-domain hosts.

Compute "registered domain" with the Public Suffix List, not by taking the last two labels; otherwise `co.uk` and cloud provider suffixes dominate every aggregation.
