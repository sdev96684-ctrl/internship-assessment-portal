# Salesforce Developer Facts Registry (`docs/salesforce/FACTS.md`)

Single authoritative fact source derived from `docs/salesforce/salesforce_questions.docx` (items 1–52). Auto-approved questions MUST cite a `source_fact` (`F01`–`F52`) from this file. No invented limits or version-specific claims beyond the DOCX are permitted without an `external, needs Salesforce review` marker.

## Salesforce Basics (`sf_fundamentals`)
- **F01** (DOCX 1): CRM manages customer data, sales, and service in one cloud platform.
- **F02** (DOCX 2): In Salesforce, an object maps to a table, a field maps to a column, and a record maps to a row.
- **F03** (DOCX 3): Standard objects are built in (such as `Account` and `Contact`); custom objects are user-created and end in `__c`.
- **F04** (DOCX 4): A Lead is an unqualified prospect, a Contact is a known person, and an Opportunity is a potential deal.
- **F05** (DOCX 5): Converting a Lead creates or links an Account and Contact, and optionally an Opportunity.
- **F06** (DOCX 6): A sandbox is a copy of the org used for development and testing.

## Data Model (`sf_data_model`)
- **F07** (DOCX 7): Lookup is loosely linked; master-detail is tightly linked, with cascade delete, inherited sharing, and roll-up summary fields.
- **F08** (DOCX 8): A many-to-many relationship is created using a junction object with two master-detail fields.
- **F09** (DOCX 9): A roll-up summary field computes `COUNT`, `SUM`, `MIN`, or `MAX` of child records and displays it on the master record.
- **F10** (DOCX 10): An External ID is used for matching records in upserts and integrations.
- **F11** (DOCX 11): A formula field calculates a read-only value; a validation rule blocks an invalid save.

## Security (`sf_security`)
- **F12** (DOCX 12): Each user has one required profile; permission sets add optional extra access.
- **F13** (DOCX 13): Organization-wide defaults (OWD) define the baseline access to records a user does not own.
- **F14** (DOCX 14): A role affects record visibility through the hierarchy; a profile sets object, field, and system permissions.
- **F15** (DOCX 15): When OWD is Private, access can be opened via role hierarchy, sharing rules, teams, manual sharing, or Apex sharing.
- **F16** (DOCX 16): To hide a field from some users, use field-level security (FLS), not just the page layout.

## Automation (`sf_automation_flow`)
- **F17** (DOCX 17): The main types of Flow are screen, record-triggered, scheduled, platform event-triggered, and autolaunched.
- **F18** (DOCX 18): Use a before-save flow for fast updates to the same record; use an after-save flow for related records and other actions.
- **F19** (DOCX 19): Use Flow for new automation; Workflow Rules and Process Builder are legacy.
- **F20** (DOCX 20): Choose Apex over Flow for complex logic, large data volumes, or advanced error handling.

## Apex and SOQL (`sf_apex`, `sf_soql_dml`)
- **F21** (DOCX 21): A `List` is ordered with duplicates allowed; a `Set` stores unique values; a `Map` stores key-value pairs.
- **F22** (DOCX 22): SOQL queries an object and its related objects; SOSL is a text search across many objects.
- **F23** (DOCX 23): Governor limits are per-transaction limits, such as 100 synchronous SOQL queries and 150 DML statements.
- **F24** (DOCX 24): Bulkification means handling many records at once, with no SOQL or DML inside loops.
- **F25** (DOCX 25): Use a before trigger to change the same record before saving; use an after trigger to work with record IDs and related records.
- **F26** (DOCX 26): `Trigger.new` holds the new versions of the records; `Trigger.old` holds the previous versions of the records.
- **F27** (DOCX 27): `insert` is all-or-nothing; `Database.insert(records, false)` allows partial success.
- **F28** (DOCX 28): Production deployment requires at least 75% overall test coverage and some coverage on every trigger; good tests also use assertions.
- **F29** (DOCX 29): The types of asynchronous Apex are Future, Queueable, Batch, and Scheduled.

## Lightning Web Components (`sf_lwc`)
- **F30** (DOCX 30): A Lightning Web Component (LWC) consists of HTML, JS, and `js-meta.xml`, with optional CSS.
- **F31** (DOCX 31): In LWC, `@api` exposes a public property, `@wire` uses the reactive data service, and `@track` tracks changes inside objects and arrays (fields are reactive by default).
- **F32** (DOCX 32): Parent-to-child LWC communication flows down through `@api` properties; child-to-parent communication flows up through custom events.
- **F33** (DOCX 33): Wired Apex calls are automatic and reactive; imperative Apex calls are invoked on demand.

## Practical Scenarios & Attitude (`sf_scenarios`, `sf_soql_dml`, `sf_apex`, `sf_security`, `sf_automation_flow`)
- **F34** (DOCX 34): Making Phone mandatory only when Lead Source is `"Web"` is implemented with a validation rule.
- **F35** (DOCX 35): When two users share a profile and only one should delete Accounts, grant Delete via a permission set for that user.
- **F36** (DOCX 36): Showing the count of Contacts on an Account requires a Flow or Apex trigger, because Account–Contact is not master-detail.
- **F37** (DOCX 37): A trigger that works for 1 record but fails for 200 likely has SOQL or DML inside a loop.
- **F38** (DOCX 38): To query Accounts with no Contacts in SOQL: `SELECT Id, Name FROM Account WHERE Id NOT IN (SELECT AccountId FROM Contact WHERE AccountId != null)`. Trap: `NOT IN` with a `NULL` in the subquery returns no rows, so `AccountId != null` is required.
- **F39** (DOCX 39): Preventing duplicate Contacts by email uses a before trigger, a `Set` of emails, one query outside the loop, `addError()`, and an in-batch duplicate check.
- **F40** (DOCX 40, unscored profile note): Trailhead modules, certifications, or projects completed (specific names and learnings).
- **F41** (DOCX 41, unscored profile note): Explanation of something built in Salesforce and one problem solved.
- **F42** (DOCX 42): Approach to an unseen error: read the error message, check debug logs, search docs, then ask for help.

## Coding Problems (`problem_solving`, `sf_soql_dml`, `sf_apex`)
- **F43** (DOCX 43): Sum even numbers in a list using loops and modulo conditions.
- **F44** (DOCX 44): FizzBuzz from 1 to N: check divisibility by 15 (`FizzBuzz`) before 3 (`Fizz`) and 5 (`Buzz`).
- **F45** (DOCX 45): Find the maximum without sorting by initializing from the first element (not `0`) so negative numbers work; handle empty/null input.
- **F46** (DOCX 46): Factorial (`0..20`): use `Long` rather than `Integer` because factorials grow rapidly; `Long` overflows above `20!`.
- **F47** (DOCX 47): Reverse a string without `reverse()` by iterating from the last index to `0`.
- **F48** (DOCX 48): Palindrome check: in Apex, `==` on strings ignores case while `equals()` is case-sensitive.
- **F49** (DOCX 49): Remove duplicates while preserving order (`Set.add()` returns `true` only when the item is new).
- **F50** (DOCX 50): Count character frequencies using a `Map`/dictionary.
- **F51** (DOCX 51): Count Contacts per Account using one grouped aggregate query outside any loop (SQLite equivalent: `LEFT JOIN` + `GROUP BY` including accounts with 0 contacts).
- **F52** (DOCX 52): Before insert/update trigger setting `Rating = 'Hot'` when `AnnualRevenue != null && AnnualRevenue > 1000000` (strictly above 1,000,000, no DML in before trigger, null-safe).

## External / Practical PDF Topics (`external, needs Salesforce review`)
- **EXT-01** (`external, needs Salesforce review`): Custom App creation and navigation setup (Practical Task 1).
- **EXT-02** (`external, needs Salesforce review`): Duplicate prevention for manual and bulk import using matching/duplicate rules or bulk-safe trigger logic (Practical Task 2).
- **EXT-03** (`external, needs Salesforce review`): Assignment notifications via Flow/custom notification automation (Practical Task 3).
- **EXT-04** (`external, needs Salesforce review`): Custom Lead LWC UI with search, sorting, pagination, loading indicators, and success/error handling (Practical Task 4).
- **EXT-05** (`external, needs Salesforce review`): Record-level access (`with sharing`, OWD/sharing rules, UI visibility checks) for Sales Representatives (Practical Task 5).
- **EXT-06** (`external, needs Salesforce review`): Secure PDF-only file upload validating magic bytes/content signature, rejecting renamed extensions, enforcing CRUD/FLS (Practical Task 6).
- **EXT-07** (`external, needs Salesforce review`): Apex REST (`@RestResource`, `@HttpPost`), external caller authentication basics, and meaningful HTTP status codes (Practical Task 7).
- **EXT-08** (`external, needs Salesforce review`): 1GP vs 2GP packaging, package versions, and installation instructions (Practical Task 8).
- **EXT-09** (`external, needs Salesforce review`): Best practices: bulk safety, exception handling, governor limits, reusable code, and security (Practical Task 9).
