# Device Identification

## Approach

No single attribute identifies a device. Collect independent signals across layers, then state a conclusion with confidence and the evidence behind it. Start passive: the network already knows a great deal.

Three questions, usually in this order:
1. **What is it?** (type, vendor, OS, role)
2. **Where is it?** (switch port, AP, VLAN, physical location)
3. **Whose is it and should it be here?** (owner, authorization, inventory match)

## Signals by layer

| Layer | Signal | How to get it | Reliability notes |
|---|---|---|---|
| L2 | MAC OUI | ARP/ND tables, switch MAC table, DHCP leases, `arp-scan` | Vendor of the NIC, not the product. Randomized addresses defeat it |
| L2 | LLDP / CDP | `show lldp neighbors detail`, `show cdp neighbors detail`, `lldpctl` | Self-reported system name, model, capabilities, management IP; excellent for network gear, phones, APs |
| L2/L3 | DHCP fingerprint | Option 55 (parameter request list order), 60 (vendor class), 12 (hostname), 61 (client ID), 81 (FQDN) | Strong OS/device-class indicator; compare against Fingerbank-style databases |
| L3 | Initial TTL / hop limit | Any captured packet | 64 Linux/macOS/iOS/Android/most embedded; 128 Windows; 255 network OSes and some Unix. Subtract hops |
| L4 | TCP SYN fingerprint | p0f, Zeek, `tcpdump` | Window size, MSS, option order, window scale: distinguishes OS families passively |
| Discovery | mDNS / DNS-SD, SSDP/UPnP, WS-Discovery, NetBIOS, LLMNR | Passive listening on the segment; `avahi-browse -art`, `nbtscan` | Devices announce model and services (`_airplay`, `_ipp`, `_googlecast`, `_hap`) |
| App | Service banners | `nmap -sV`, `nc`, `curl -I` | SSH version strings, HTTP `Server`, SMB negotiation, RDP NTLM info, TLS certificate subject/issuer |
| App | TLS / SSH client fingerprints | JA3/JA4, JA4+ suite, HASSH from Zeek/Suricata | Identifies the *software stack*; good for spotting embedded stacks and malware families |
| App | HTTP User-Agent, NTP/update server destinations | Proxy and DNS logs | Vendor cloud endpoints reveal IoT brands even when everything else is opaque |
| Mgmt | SNMP `sysDescr`, `sysObjectID`, `sysName`, ENTITY-MIB | `snmpget`/`snmpwalk` (prefer v3) | Authoritative for managed infrastructure |
| Active | Nmap OS detection | `nmap -O --osscan-guess` | Needs one open and one closed port; treat as corroboration |

**Randomized MACs:** if the second hex digit of the first octet is `2`, `6`, `A`, or `E`, the address is locally administered. Modern phones, tablets, and laptops use per-network or rotating private addresses, so OUI lookup returns nothing and one device may appear as several. Fall back to DHCP fingerprint, hostname, 802.1X identity, and behavior. Locally administered addresses also appear on virtual interfaces, containers, and some clustering/FHRP setups (VRRP `00:00:5e:00:01:xx` and HSRP `00:00:0c:07:ac:xx` are well-known virtual MACs, not randomized).

## Port hints

| Port(s) | Suggests |
|---|---|
| 9100, 515, 631 | Printer (JetDirect raw, LPD, IPP) |
| 554, 8554, 37777, 8000 | IP camera / NVR (RTSP, vendor ports) |
| 5060/5061, 2000 | VoIP phone or PBX (SIP, Cisco SCCP) |
| 161, 22/23, 830 | Managed network device (SNMP, CLI, NETCONF) |
| 8291, 8728 | MikroTik (Winbox, API) |
| 623 UDP | BMC (IPMI): iLO, iDRAC, generic |
| 902, 443 with VMware cert | ESXi |
| 135, 139, 445, 3389, 5985 | Windows host |
| 88, 389, 636, 3268, 53 together | Active Directory domain controller |
| 62078 | Apple iOS device (lockdown) |
| 5353 UDP, 1900 UDP, 3702 UDP | Consumer/IoT discovery (mDNS, SSDP, WS-Discovery) |
| 1883, 8883 | MQTT (IoT broker or client) |
| 7547 | CPE management (TR-069) |
| 502, 102, 44818, 20000, 47808 UDP, 4840 | OT/BMS: Modbus, S7, EtherNet/IP, DNP3, BACnet, OPC UA |
| 2049, 111, 3260, 5000/5001 | NAS / storage (NFS, iSCSI, vendor UI) |

Hints only. Confirm with a banner or a second signal.

## Locating a device

From an IP address to a physical port:

```text
1. IP -> MAC        show ip arp <ip>            (on the gateway for that subnet)
2. MAC -> port      show mac address-table address <mac>
3. Port type?       If it is a trunk/uplink, the device is downstream:
                    show cdp/lldp neighbors <port> detail -> go to that switch, repeat step 2
4. Edge port        show interfaces <port> status / description, patch records, PoE draw
                    (show power inline <port>), 802.1X session (show access-session interface <port> details)
```
Junos: `show arp hostname <ip>`, `show ethernet-switching table | match <mac>`. Linux bridge: `ip neigh show <ip>`, `bridge fdb show | grep -i <mac>`.

Wireless: the controller knows AP, SSID, RSSI, and 802.1X identity per client MAC; that gives location to within one AP's coverage. Entries age out: if the ARP or MAC entry is gone, ping the address from the gateway to repopulate, or use DHCP snooping bindings and historical NAC/RADIUS accounting.

A MAC seen on many ports, or many MACs on one edge port, means a downstream unmanaged switch, hypervisor, AP in bridge mode, or a loop.

## Discovery commands

```bash
# Passive: listen for what the segment announces (no packets sent)
sudo tcpdump -i <iface> -nn -e 'arp or udp port 67 or udp port 68 or udp port 5353 or udp port 1900 or udp port 137 or udp port 3702 or ether proto 0x88cc'
sudo p0f -i <iface>

# DHCP fingerprints from a capture
tshark -r cap.pcap -Y 'dhcp.option.dhcp == 1 || dhcp.option.dhcp == 3' -T fields \
  -e eth.src -e dhcp.option.hostname -e dhcp.option.vendor_class_id -e dhcp.option.request_list_item

# Active, local segment
sudo arp-scan --localnet
sudo nmap -sn -n -PR <cidr> -oA l2_sweep

# Active identification of a short list
sudo nmap -sS -sV -O --osscan-guess -n -Pn --top-ports 200 --script "banner,ssl-cert,ssh-hostkey,http-title,nbstat,smb-os-discovery,snmp-sysdescr" -iL targets.txt -oA ident

# SNMPv3 system group
snmpwalk -v3 -l authPriv -u <user> -a SHA -A <authpass> -x AES -X <privpass> <host> 1.3.6.1.2.1.1

# Service announcements
avahi-browse -art            # mDNS / DNS-SD
```

## Inventory sources to reconcile

DHCP leases and reservations, switch MAC/ARP tables and LLDP, wireless controller client lists, NAC/RADIUS accounting, flow records (who is actually talking), DNS logs, EDR/MDM agent lists, vulnerability scanner results, hypervisor and cloud provider APIs, CMDB. The valuable output is the **differences**: devices on the wire with no agent, no owner, or no CMDB record; CMDB entries never seen on the network.

## Rogue and unknown device workflow

1. **Collect passively first:** MAC, IP, hostname, DHCP fingerprint, first/last seen, VLAN, switch port or AP.
2. **Characterize behavior:** destinations and ports from flow/DNS/proxy logs. Vendor cloud endpoints and update servers often identify the product outright.
3. **Locate** the port/AP and physical location.
4. **Probe actively** if still unknown and the segment tolerates it.
5. **Classify:** managed-but-unregistered, sanctioned unmanaged (printer, IoT), personal device, or unauthorized infrastructure. Indicators of the last: a second DHCP server, an unexpected router advertisement, STP BPDUs or multiple MACs from an access port, an SSID bridged to the wired LAN, NAT behavior (mixed TTLs or OS fingerprints behind one IP).
6. **Act per policy:** quarantine VLAN or port shutdown via NAC, with evidence preserved (port, MAC, timestamps, capture) before disconnecting.

Controls that make this routine: 802.1X/MAB with profiling, DHCP snooping, RA guard, port security, alerts on new MAC/OUI per VLAN and on DHCP fingerprint changes for a known MAC (spoofing).

## Fragile devices

OT/ICS controllers, building management, medical devices, older printers, and VoIP phones can fault or reboot under active scanning, version probes, or malformed-packet OS detection. In those segments use passive identification (SPAN plus Zeek or a purpose-built OT monitor, switch tables, DHCP), protocol-native read-only queries agreed with the asset owner, and vendor documentation. If active scanning is approved: one host at a time, low rate, short port list, no `-sV`/`-O`/NSE at first, during a maintenance window.

## Reporting an identification

State: the conclusion, confidence (high/medium/low), each supporting signal with its source, anything contradictory, and the single next step that would raise confidence. Example: "Likely an Axis IP camera (medium-high): OUI registered to Axis, DHCP vendor class contains 'AXIS', RTSP on 554 and HTTP title names the model. Not confirmed against inventory; switch port Gi1/0/14 on IDF-2 draws 6 W PoE."
