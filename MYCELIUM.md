# SkipoBLOOD — Mycelium service addressing and composition

Skipo applications are collections of KLOKS services. Each application owns its own Mycelium Alpha network. Mycelium Omega bridges selected services between independent Alpha networks.

## Addressing

Local services use their unqualified service name:

`service-A`

A service in another connected application uses an application namespace:

`appZ/service-A`

The namespace is only added for cross-application resolution. The service remains named `service-A` inside App Z, and App Z continues to own its registry, Pods, instances, lifecycle and access policy.

The `skipo_blood.service_address` module provides a typed local/remote address value and a canonical display form. It does not itself perform discovery, authorization, transport, or service execution.

## Composition

A running service can compose local and remote service invocations as ordinary function-like service calls. A remote address selects the Omega bridge; the destination Alpha performs final local Fiber routing.

Composition may span multiple applications. Results return to the original caller, and structured errors propagate through the chain with their originating application/service and correlation context intact.

Skipo owns application-level composition and configuration. It does not reimplement Alpha's local routing, Omega's bridge, or Krnl's transport adapters.
