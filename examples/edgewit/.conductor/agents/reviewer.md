<!-- slot: refs -->
; in Edgewit, the OpenSearch docs in `opensearch_refs`
<!-- slot: review -->
- **Edgewit:** is there a tantivy feature that already does this? OpenSearch is the source of truth for every endpoint.
<!-- slot: attack -->
- **Durability:** `kill -9` during writes, torn WAL tails, a restart during recovery, a full disk.
- **In Edgewit,** the references are the OpenSearch docs: check error `type` values too. Memory must stay under the CI limit; try slowloris streams.
<!-- slot: high-risk -->
In Edgewit, high-risk includes WAL durability and the Dockerfile.
<!-- slot: human -->
Also ask for a human when the image size gate needs approval, or the PR touches the Dockerfile.
