"""Build and verify data/salesforce/apex_coding.json (10 Apex static-review track_code problems)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT))

from app.services.apex_static_review import DEFAULT_APEX_RUBRIC, analyze_apex_static


def main() -> int:
    rubric_with_add_error = [
        {"key": "bulkified_collections", "label": "Bulkified collections (Set/Map/List)", "weight": 15},
        {"key": "no_soql_in_loop", "label": "No SOQL queries inside loops", "weight": 20},
        {"key": "no_dml_in_loop", "label": "No DML statements inside loops", "weight": 20},
        {"key": "null_safety", "label": "Null / blank checks present", "weight": 15},
        {"key": "uses_add_error", "label": "Uses addError() for invalid records", "weight": 15},
        {"key": "separation_of_concerns", "label": "Handler / service separation", "weight": 15},
    ]

    specs = [
        ("Bulk-Safe Duplicate Email Prevention Trigger Handler", "apex_dup_email_trigger", ["apex", "triggers", "bulkification"], rubric_with_add_error,
         "Write a bulk-safe ContactTriggerHandler preventing duplicate Email values inside the same batch and against existing Contact records.",
         "public class ContactTriggerHandler {\n  public static void checkDuplicates(List<Contact> rows) {\n    Set<String> seen = new Set<String>();\n    for (Contact c : rows) {\n      if (String.isNotBlank(c.Email)) { seen.add(c.Email.toLowerCase()); }\n    }\n    Set<String> existing = new Set<String>();\n    for (Contact e : [SELECT Email FROM Contact WHERE Email IN :seen]) {\n      if (e.Email != null) { existing.add(e.Email.toLowerCase()); }\n    }\n    Set<String> batch = new Set<String>();\n    for (Contact c : rows) {\n      if (String.isBlank(c.Email)) continue;\n      String k = c.Email.toLowerCase();\n      if (existing.contains(k) || !batch.add(k)) { c.Email.addError('Duplicate email'); }\n    }\n  }\n}"),
        ("Queueable Apex Callout Chain Handler", "apex_queueable_chain", ["apex", "async", "queueable"], DEFAULT_APEX_RUBRIC,
         "Write a bulk-safe Queueable class processing Account IDs in batches and chaining the next job safely.",
         "public class AccountSyncQueueable implements Queueable {\n  private List<Id> ids;\n  public AccountSyncQueueable(List<Id> ids) { this.ids = ids; }\n  public void execute(QueueableContext ctx) {\n    if (ids == null || ids.isEmpty()) return;\n    List<Account> accts = [SELECT Id, Name FROM Account WHERE Id IN :ids];\n    List<Account> toUpdate = new List<Account>();\n    for (Account a : accts) {\n      if (a.Name != null) { toUpdate.add(a); }\n    }\n    if (!toUpdate.isEmpty()) update toUpdate;\n  }\n}"),
        ("Apex REST Resource Endpoint With Validation", "apex_rest_resource", ["apex", "rest", "integration"], DEFAULT_APEX_RUBRIC,
         "Write an @RestResource class handling @HttpPost lead creation with null checks and meaningful HTTP status codes.",
         "@RestResource(urlMapping='/leads/*')\nglobal with sharing class LeadRestResource {\n  @HttpPost\n  global static String createLead(String lastName, String company) {\n    if (String.isBlank(lastName) || String.isBlank(company)) {\n      RestContext.response.statusCode = 400;\n      return 'Missing required fields';\n    }\n    List<Lead> toInsert = new List<Lead>{ new Lead(LastName=lastName, Company=company) };\n    insert toInsert;\n    RestContext.response.statusCode = 201;\n    return toInsert[0].Id;\n  }\n}"),
        ("Bulk-Safe Account Contact Rollup Handler", "apex_rollup_handler", ["apex", "triggers", "aggregation"], DEFAULT_APEX_RUBRIC,
         "Write a ContactRollupHandler updating Account.Contact_Count__c in bulk using AggregateResult and Maps.",
         "public class ContactRollupHandler {\n  public static void rollup(Set<Id> acctIds) {\n    if (acctIds == null || acctIds.isEmpty()) return;\n    Map<Id, Account> updates = new Map<Id, Account>();\n    for (Id aid : acctIds) { updates.put(aid, new Account(Id=aid, Description='0')); }\n    for (AggregateResult ar : [SELECT AccountId, COUNT(Id) cnt FROM Contact WHERE AccountId IN :acctIds GROUP BY AccountId]) {\n      Id aid = (Id) ar.get('AccountId');\n      updates.get(aid).Description = String.valueOf(ar.get('cnt'));\n    }\n    update updates.values();\n  }\n}"),
        ("Bulk-Safe Lead Assignment Notification Handler", "apex_lead_notify_handler", ["apex", "triggers", "notifications"], DEFAULT_APEX_RUBRIC,
         "Write a LeadNotificationHandler queueing assignment notifications cleanly without DML or SOQL in loops.",
         "public class LeadNotificationHandler {\n  public static void notifyOwners(List<Lead> leads) {\n    if (leads == null) return;\n    Set<Id> ownerIds = new Set<Id>();\n    for (Lead l : leads) { if (l.OwnerId != null) ownerIds.add(l.OwnerId); }\n    Map<Id, User> owners = new Map<Id, User>([SELECT Id, Email FROM User WHERE Id IN :ownerIds]);\n    List<Task> tasks = new List<Task>();\n    for (Lead l : leads) {\n      if (owners.containsKey(l.OwnerId)) tasks.add(new Task(Subject='Follow up', WhoId=l.Id, OwnerId=l.OwnerId));\n    }\n    if (!tasks.isEmpty()) insert tasks;\n  }\n}"),
        ("Opportunity Stage Audit History Handler", "apex_opp_audit_handler", ["apex", "triggers", "audit"], DEFAULT_APEX_RUBRIC,
         "Write an OpportunityAuditHandler inserting audit records when StageName changes across a bulk update.",
         "public class OpportunityAuditHandler {\n  public static void logStageChanges(List<Opportunity> news, Map<Id, Opportunity> oldMap) {\n    List<Task> logs = new List<Task>();\n    for (Opportunity o : news) {\n      Opportunity prev = oldMap != null ? oldMap.get(o.Id) : null;\n      if (prev != null && prev.StageName != o.StageName) {\n        logs.add(new Task(Subject='Stage Changed', WhatId=o.Id));\n      }\n    }\n    if (!logs.isEmpty()) insert logs;\n  }\n}"),
        ("Batch Apex Stale Record Archiver", "apex_batch_archiver", ["apex", "batch", "limits"], DEFAULT_APEX_RUBRIC,
         "Write a Batchable Apex class archiving stale records in scope without DML inside loops.",
         "public class StaleCaseBatch implements Database.Batchable<SObject> {\n  public Database.QueryLocator start(Database.BatchableContext bc) {\n    return Database.getQueryLocator('SELECT Id, Status FROM Case WHERE Status = \\'Closed\\'');\n  }\n  public void execute(Database.BatchableContext bc, List<Case> scope) {\n    List<Case> updates = new List<Case>();\n    for (Case c : scope) {\n      if (c.Status != null) { c.Description = 'Archived'; updates.add(c); }\n    }\n    if (!updates.isEmpty()) Database.update(updates, false);\n  }\n  public void finish(Database.BatchableContext bc) {}\n}"),
        ("Case Escalation SLA Handler", "apex_case_sla_handler", ["apex", "triggers", "sla"], DEFAULT_APEX_RUBRIC,
         "Write a CaseEscalationHandler flagging high-priority open cases in bulk.",
         "public class CaseEscalationHandler {\n  public static void flagCases(List<Case> cases) {\n    if (cases == null) return;\n    List<Case> escalated = new List<Case>();\n    for (Case c : cases) {\n      if (c.Priority != null && c.Priority == 'High') { c.IsEscalated = true; escalated.add(c); }\n    }\n    if (!escalated.isEmpty()) update escalated;\n  }\n}"),
        ("Primary Contact Validation Handler", "apex_primary_contact_handler", ["apex", "triggers", "validation"], rubric_with_add_error,
         "Write a PrimaryContactHandler rejecting a second primary contact per Account using addError().",
         "public class PrimaryContactHandler {\n  public static void validate(List<Contact> rows) {\n    Set<Id> acctIds = new Set<Id>();\n    for (Contact c : rows) { if (c.AccountId != null) acctIds.add(c.AccountId); }\n    Set<Id> hasPrimary = new Set<Id>();\n    for (Contact e : [SELECT AccountId FROM Contact WHERE AccountId IN :acctIds]) { hasPrimary.add(e.AccountId); }\n    for (Contact c : rows) {\n      if (c.AccountId != null && hasPrimary.contains(c.AccountId)) { c.addError('Primary exists'); }\n    }\n  }\n}"),
        ("Document Upload Security Validator Service", "apex_doc_security_service", ["apex", "security", "crud"], rubric_with_add_error,
         "Write a ContentVersionService rejecting non-PDF files and empty titles cleanly with addError().",
         "public with sharing class ContentVersionService {\n  public static void validatePdf(List<ContentVersion> files) {\n    if (files == null) return;\n    for (ContentVersion cv : files) {\n      if (String.isBlank(cv.Title) || cv.FileExtension == null || cv.FileExtension.toLowerCase() != 'pdf') {\n        cv.addError('Only PDF files allowed');\n      }\n    }\n  }\n}"),
    ]

    out = []
    for title, tag, tags, rubric, stmt, ref in specs:
        res = analyze_apex_static(ref, rubric)
        if res["score_percent"] != 100.0:
            raise RuntimeError(f"Apex ref failed static checks on {title}: {res}")
        out.append({
            "track": "salesforce_developer",
            "category": "coding",
            "problem_type": "apex",
            "slot": "track_code",
            "language": "apex",
            "estimated_minutes": 18,
            "concept_tag": tag,
            "concept_tags": tags,
            "difficulty": "hard",
            "difficulty_level": 4,
            "primary_skill": "Apex and SOQL",
            "title": title,
            "statement": f"Apex (Static review — reviewed by evaluators and NOT executed; write from scratch). {stmt}",
            "input_format": "Apex class/trigger code.",
            "output_format": "Evaluated statically against bulkification, loop safety, null safety, and handler separation rubric.",
            "constraints": "Reviewed statically; no Run button. Mandatory HR review before final score.",
            "starter_code": "",
            "reference_solution": ref,
            "approach_notes": "Keep all SOQL/DML outside loops, guard against nulls, and separate logic into handler/service classes.",
            "rubric": rubric,
            "sample_cases": [],
            "hidden_cases": [],
        })

    out_path = _ROOT / "data" / "salesforce" / "apex_coding.json"
    out_path.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"Wrote {len(out)} verified Apex static-review problems to {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
