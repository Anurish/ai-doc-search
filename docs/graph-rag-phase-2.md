# Graph retrieval verification

The graph uses a PostgreSQL relationship table keyed to the existing source chunks. Its typed entity keys normalize case, Unicode and whitespace. Ingestion extracts explicit relationship statements and quoted references. A background pass builds the same index for existing documents without re-embedding. Relationships follow chunk replacement and deletion. Graph reads use the source document’s current effective dates and return its page, section and supporting excerpt.

Graph search can anchor on an exact entity or use existing hybrid search for discovery. The traversal follows up to three hops, tracks visited entities and relationships, and stops at the configured result budget. Its scope comes from the authenticated workspace and selected documents. Filename references only traverse uniquely identified selected documents. Relationship verification means the index found an explicit statement in the source. Contradictory statements remain separate evidence.

Optional provider-assisted extraction requires `RESEARCH_GRAPH_INFERENCE_ENABLED` and the `extract_graph_relationships` option on the approved agent request. The existing graph accepts a proposal only from a quote it retrieved during that turn and validates the quote and both names against the scoped source before storing it. Proposals are marked inferred. They are hidden by default and cannot drive another hop. Live provider extraction remains BLOCKED in the isolated setup.

The isolated migration and cumulative backend run passed 95 tests in 50.19 seconds. Three focused graph tests passed again after the final scope recheck. The live-service graph test covered two- and three-hop paths, provenance, future edges, conflicting provisions, a separate exception, duplicate filenames, an out-of-scope document ID and source deletion. Three Edge workflows passed for the preserved temporal and Automatic flows.

An initial cumulative run uncovered a metadata queue delay under several pending updates. Processing a bounded batch in each idle poll restored the existing synchronization contract without changing the test timeout.
