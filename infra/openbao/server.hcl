# OpenBao server-mode configuration used by the prod compose overlay (infra/compose/prod.yml).
# Listener is plain HTTP on the internal compose network only; it is never published to the host
# or through the tunnel.
# Swap must be off or encrypted on the host (OpenBao no longer mlocks); pod-userdata.sh disables it.
ui            = false
api_addr      = "http://openbao:8200"

storage "file" {
  path = "/openbao/file"
}

listener "tcp" {
  address     = "0.0.0.0:8200"
  tls_disable = true
  telemetry {
    unauthenticated_metrics_access = true
  }
}

telemetry {
  prometheus_retention_time = "30s"
  disable_hostname          = true
}
