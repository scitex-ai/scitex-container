# Apptainer on Linux and HPC

Use the facility's Apptainer and job submission instructions. Each application
documents its batch command, inputs, environment and writable output mounts.
For an application that supports a common OCI image, build or pull a SIF from
the same platform-specific digest, then execute the application's batch command.

```sh
apptainer pull app.sif 'docker://registry.example.org/team/app@sha256:<digest>'
```

Record the source digest and SIF checksum with the run. On Windows, Apptainer
runs in a Linux environment such as WSL2. [Apptainer OCI support](https://apptainer.org/docs/user/latest/docker_and_oci.html)
