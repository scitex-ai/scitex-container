# Podman

Consult [Podman installation](https://podman.io/docs/installation). On Windows,
Podman uses a Linux virtual machine. From PowerShell, initialize it once and
start it before checking the engine.

```powershell
podman machine init
podman machine start
podman info
```

Use the application's Podman instructions when provided. Qualify its port
binding, volume mounts, writes, and health check on the intended host. A
successful Docker test establishes that profile's Docker result.
