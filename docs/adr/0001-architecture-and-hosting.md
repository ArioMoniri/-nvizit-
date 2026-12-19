# ADR 0001: Architecture and hosting

Date: 2026-12-10. Status: accepted for staging, revisit before pilot. Superseded in part: the clinician app
(`klinik.` origin) was never shipped and is not planned, so there are two web apps (booth, ops); for the on-prem
rebuild, hosting, domains and the identity server are replaced by `docs/roadmap/onprem-rebuild.md`. The rest
still describes the cloud deployment.

## Decision

- Three web apps on three origins (`onvizit.` booth, `klinik.` clinician, `ops.` operations), each with its own Keycloak realm and cookie. The ops console is a separate deployment and image.
- A Python backend split into `api` (state, events, signatures, consent), `inference` (all model calls) and `metrics` (server-side observability queries for ops). Only `api` writes patient state.
- An append-only event store is the source of truth. The protocol engine is a pure function of the event list, so any session can be replayed and checked (P15).
- Observability: OpenTelemetry into Prometheus, Loki, Tempo, Alertmanager and Grafana; GlitchTip for errors; a blackbox probe for synthetic checks.

## Hosting today, and why

The AWS account's deploy user can launch EC2 only through the `t3-pod` launch template in eu-central-1. It cannot open inbound ports, use ECR, RDS, load balancers, ACM, Route 53 or Secrets Manager, and every region it can use has its GPU quota taken by other workloads.

So, for staging:

- The whole stack runs with docker compose on one pod in eu-central-1, reached through an outbound-only Cloudflare Tunnel. Secrets live in OpenBao on the box.
- The LLM runs on an on-demand Lambda Cloud GPU that starts when a booth session begins and is terminated after it goes idle. Sessions keep working on deterministic fallbacks while it is cold.

## Before the pilot

- Grant the policy in `infra/aws/iam-policy-recommended.json` (or move to a dedicated account) and deploy the k8s overlay with managed Postgres, ALB and ACM.
- Move the GPU to eu-central-1 after a quota increase, or get explicit hospital approval for the cross-border transfer.
