# Container deployment

SciTeX packages use `container/README.md` as the entry point for container
deployment. A package that ships a runtime profile places its instructions
and recipes under `container/<runtime>/`.

| Runtime | Deployment guide |
| --- | --- |
| Docker | [Linux Docker Engine and Windows Docker Desktop](docker/README.md) |
| Apptainer | [Linux batch and HPC execution](apptainer/README.md) |
| Podman | [Linux Podman and Podman machine on Windows](podman/README.md) |

Each application documents its image, launch command, port, project mounts,
outputs, and a smoke check. Dependencies are declared in the package's Python
metadata and system dependency provider. Record each tested host and engine
with the image revision. Use a pinned Linux OCI image for Docker and for
building an Apptainer SIF where the application supports both profiles.
