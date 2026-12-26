// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2025-2026 Epsilon Records
// Which IP addresses the page reader may connect to: public ones only.
import { BlockList, isIP } from "node:net";
import { networkInterfaces } from "node:os";

const blocked = new BlockList();
for (const [network, prefix] of [
  ["0.0.0.0", 8], // this host
  ["10.0.0.0", 8], // private
  ["100.64.0.0", 10], // carrier NAT, Tailscale, Alibaba metadata
  ["127.0.0.0", 8], // loopback
  ["168.63.129.16", 32], // Azure's metadata and agent service
  ["169.254.0.0", 16], // link-local, most cloud metadata
  ["172.16.0.0", 12], // private
  ["192.0.0.0", 24], // protocol assignments, Oracle metadata
  ["192.0.2.0", 24], // documentation
  ["192.88.99.0", 24], // 6to4 relays
  ["192.168.0.0", 16], // private
  ["198.18.0.0", 15], // benchmarking
  ["198.51.100.0", 24], // documentation
  ["203.0.113.0", 24], // documentation
  ["224.0.0.0", 3], // multicast, reserved, broadcast
]) {
  blocked.addSubnet(network, prefix, "ipv4");
}
for (const [network, prefix] of [
  ["2001::", 23], // protocol assignments, including Teredo
  ["2001:db8::", 32], // documentation
  ["2002::", 16], // 6to4, which can wrap a private IPv4 address
  ["3fff::", 20], // documentation
]) {
  blocked.addSubnet(network, prefix, "ipv6");
}

// Everything public in IPv6 is here. Loopback, private, link-local, IPv4-mapped and
// NAT64 addresses are not.
const globalIPv6 = new BlockList();
globalIPv6.addSubnet("2000::", 3, "ipv6");

export function isPublicAddress(address) {
  const version = isIP(address);
  if (version === 0) return false;
  const family = `ipv${version}`;
  if (version === 6 && !globalIPv6.check(address, family)) return false;
  if (blocked.check(address, family)) return false;
  // This machine's own public address reaches its local services.
  const own = Object.values(networkInterfaces()).flat();
  return !own.some((item) => item.address === address);
}
