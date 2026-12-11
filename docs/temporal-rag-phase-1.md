# Temporal retrieval verification

PostgreSQL stores the policy metadata independently of the ingestion status and original object version. Ingestion proposes metadata from explicit front-matter declarations. The browser can edit or verify those proposals and add metadata to existing documents. Replacing metadata queues a payload-only update for the existing Qdrant points. Retrieval computes the eligible document IDs from current authorized PostgreSQL records before running either Qdrant branch. A lagging payload update therefore cannot make an inapplicable policy eligible.

An as-of date includes the start and excludes the end. A missing end date means validity is unknown unless the user confirms open-ended validity. A missing start date remains unknown. Publishing dates and upload timestamps do not determine applicability. Version discovery includes overlaps within selected families, and the existing graph can retrieve the source text for each version independently.

## Browser evidence

The isolated Edge run passed the temporal workflow and four contextual regressions. The browser displayed version 3’s `06:00` inspection on December 31, 2030 and version 4’s `08:00` inspection on January 1, 2031. On a date before both versions, it reported that no passages had known validity. After editing version 3 to overlap version 4, the same date displayed both passages. The undated `04:00` notice stayed out of every date-filtered result.

The migration upgraded the existing synthetic database in place. The isolated production frontend build and its TypeScript check succeeded. The isolated memory snapshot was 475 MiB for API, 330 MiB for the worker and 80 MiB for Qdrant. The main stack still runs its original release candidate.

The final cumulative Linux run passed all 92 tests in 40.58 seconds. The integration test denied a workspace member's attempt to edit another user's metadata, verified the date filter under dense, sparse and fused search, checked that the source chunk ID stayed stable, and read version 2 back from the real Qdrant payload. The final temporal Edge rerun passed in 16.4 seconds.

The synthetic browser run verifies local retrieval and source display. Live agent choices and semantic evaluation of conflicting policy provisions remain open under the provider exception.
