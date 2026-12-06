<!-- slot: rules -->
- Edgewit: 500 lines or fewer per file; no jemalloc in any form (`tikv-jemallocator`, `jemallocator`, `tikv-jemalloc-sys`); cite the OpenSearch docs when a test looks wrong.
- The image size gate catches new dependencies' size cost.
<!-- slot: before-finish -->
- Build and try the image locally when the change touches the server, the Dockerfile or startup: `make image`, `make e2e`, `docker run`, `docker logs`, `nc -z localhost 9200`. These run without permission prompts. Privileged containers, host-root or docker-socket mounts, `docker push` and `nc -e` are blocked.
<!-- slot: shared-code -->
- **Edgewit's shared crates** are `crates/edgewit-<purpose>/`, named for what they do (`edgewit-json`, `edgewit-time`), with no knowledge of HTTP or the server unless that is their purpose. Copy the `[package]` fields and `[lints] workspace = true` from `crates/edgewit-core/Cargo.toml` and add a one-line `description`. You never create or change `crates/edgewit-testkit-*`.
<!-- slot: secrets -->
- Edgewit reads secrets from environment variables or files (spec §6); an error names the source, such as "`EDGEWIT_AUTH_TOKEN` is not valid UTF-8".
<!-- slot: version -->
   CI tags the published image with the version.
