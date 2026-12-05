# Public design and SEO audit — 2026-12-04

Base: feature/sarela-credit-agent-v1 (d3e1cbd80551e03f2e13f4a26a676561c3dbcdf7), not main. Preserve the Credit pilot and access flow; do not advertise inactive products. Calculator pages remain publicly discoverable through static pages.

## Release blockers

- Five approved WebP landing assets are referenced by the base branch but not versioned there. Restore the approved bundle and run the existing SHA-256 uniqueness/size check before building. Do not bypass the check. The legacy home_sarela.jfif and sarela_credit.jfif have identical Git blob IDs and must not be used as distinct artwork.
- Verify the live deployed version against the branch. The live content and repository differ in some secondary-page copy.
- Run npm ci, npm run build, npm run qa:seo, npm run qa:public, npm run qa:browser, npm run qa:prerender, npm run qa:legal, npm run qa:brand, npm test -- --watch=false --browsers=ChromeHeadless. Verify production Lighthouse mobile/desktop, Search Console indexing and browser screenshots. No deployment is approved by this change.
- Verify privacy/legal operator identity, retention and backups, administrative access, current provider/data flow (including AI) and Google OAuth scope. Do not invent factual assurances or alter approved legal substance until confirmed. Legal metadata only is added here.
- Confirm approved image bytes, visual crops, actual font loading, and accessibility contrast using browser rendering. Remaining editorial/social images require individual approved artwork and raster OG sizes. No new agent is advertised as available.
