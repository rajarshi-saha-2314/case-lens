---
doc_id: POL-SANC
title: Sanctions and watchlist screening
---
> Original educational summary written for the CaseLens demo. Not legal advice and not regulator text.

## [POL-SANC-01] Purpose of screening
Banks screen customers and transaction counterparties against sanctions, politically exposed person (PEP) and internal watchlists. Dealing with a sanctioned party can be illegal regardless of the amount. Screening has to cover the customer at onboarding and periodically, plus counterparties on payments, especially international wires.

## [POL-SANC-02] Fuzzy matching and false positives
Names vary through spelling, transliteration, word order, initials and typos, so screening uses fuzzy matching. That creates false positives: a **namesake** is a different person who happens to share a listed name. A name match alone is therefore not a confirmed hit. It must be resolved with secondary identifiers such as date of birth, nationality, address, registration number and the nature of the activity.

## [POL-SANC-03] Resolving a potential match
Compare the customer or counterparty attributes with the list entry. If the identifiers do not match and the account activity is ordinary and consistent with the profile, document the reasons and close the alert as a false positive. If the identifiers match, or the activity itself is unusual (large international wires, links to high-risk jurisdictions, shell-like counterparties), escalate immediately. Confirmed sanctions matches may require freezing funds and reporting to the authorities, in addition to an STR.
