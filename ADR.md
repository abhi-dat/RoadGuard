# Architecture Decision Record

## ADR 0001: Simulate and contract hardware-dependent connectivity

**Status:** Accepted  
**Date:** 2026-12-20

### Context

RoadGuard SafePace is being started for the IIT Madras Road Safety Hackathon
2027, Theme 1. A repository-level protocol sketch or software demo cannot
establish that BLE discovery, radio range, delivery latency, phone background
behavior, or fog-node availability works reliably on real devices and roads.
Presenting such behavior as a hardware pilot without verified hardware
integration would overstate the evidence.

### Decision

- Treat the **BLE blind-curve handshake** as **[DESIGNED]** until there is an
  explicitly implemented and tested protocol. A software-only exchange may be
  marked **[SIMULATED]** and must use mocks or synthetic peers.
- Treat the **fog relay** as **[DESIGNED]** until a real relay path is
  implemented and tested. A local or virtual relay demonstration may be
  marked **[SIMULATED]**.
- Define message formats, state transitions, timeouts, and failure behavior as
  software contracts where useful. Contracts describe expected behavior; they
  do not claim that a radio, device, or relay has been exercised.
- Do not describe either feature as a hardware pilot, live network, or
  field-tested capability without corresponding evidence and an explicit
  status update.

### Consequences

- Offline development and deterministic tests remain possible.
- Protocol logic can be reviewed before hardware is available.
- Simulation results cannot establish real-world radio range, delivery, or
  safety effectiveness.
- Any later hardware integration must document tested devices, conditions,
  observed failures, and the change in status tag.
