# Sarela Growth Agent V1

Internal, read-only operator CLI in agent_service/agents/growth. No public route, no changes to Gmail OAuth, Credit, Java or Angular. It uses a separate Search Console credential for sc-domain:sarelaapp.com. Google API scope: webmasters.readonly.

## Configure on an operator machine
1. Enable Search Console API in a dedicated Google Cloud project.
2. Create a service account (no broad project IAM roles required for Search Console). In Search Console > Settings > Users and permissions, add its email with the least access that permits reading performance. Confirm it can query the property.
3. Prefer short-lived ADC/workload identity where available. For local testing only, if allowed by organization policy, store a service-account JSON key outside the repository, with restricted permissions. Never paste or commit it. Set GOOGLE_APPLICATION_CREDENTIALS to that file path.
4. From repo root, activate Python 3.11+ virtualenv, then run:

    python -m pip install -r agent_service/requirements-growth.txt
    python -m unittest agent_service.test_growth
    python -m agent_service.agents.growth --days 28 > growth-report.json

Optional --ai uses existing OPENAI_API_KEY and SARELA_AGENT_MODEL; sends aggregate metrics, not query/URL strings. Without --ai no OpenAI call. Keep report files outside public web root and Git; they may contain sensitive search terms.

## Reports
Property metrics from ungrouped queries; comparable previous period; page and query opportunities; URL variant reviews; traffic drops. Dates use Pacific Time and exclude last three days. Final-data API may still be incomplete; no guarantee of all query rows. No fabricated demand or rank tracking. Position and CTR are aggregate GSC values. No automatic edits or publishing.

## Next stages
Authenticated admin API and UI, persistence with retention controls, scheduled execution and alert deduplication, URL Inspection and sitemap audit, GA4/Bing, controlled AI-citation benchmark, editorial approval. Do not deploy as public API. Test real credentials and service permissions before production scheduling.

Official docs: https://developers.google.com/webmaster-tools/v1/searchanalytics/query and https://developers.google.com/webmaster-tools/v1/how-tos/authorizing
