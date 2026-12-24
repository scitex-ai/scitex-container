# Docker on Windows

1. Install [Docker Desktop for Windows](https://docs.docker.com/desktop/setup/install/windows-install/). On Windows 11, the per-user installer with the WSL 2 backend is suitable for Linux containers. The official instructions describe other backends and requirements.
2. Open Docker Desktop from Start, review and accept its terms if you agree, and wait for the engine to start. You can skip Docker account sign-in for local use of a supplied image archive.
3. Open PowerShell and check the server.

```powershell
docker version
docker info --format '{{.OSType}}'
docker compose version
```

The server section must be present and the OS type should report `linux`.
Run the command in the application's `container/docker/README.md`. For a
supplied image archive, load it once with `docker load -i .\app-image.tar.gz`.
Keep the app's project files together in a Windows folder and use the
application's bind-mount instructions so edits stay in that folder.

If the CLI cannot reach the engine, check Docker Desktop's status. Its
Troubleshoot menu can restart Docker Desktop. For the WSL 2 backend, verify
WSL with `wsl --version`. [Troubleshooting](https://docs.docker.com/desktop/troubleshoot-and-support/troubleshoot/)
