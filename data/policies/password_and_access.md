---
doc_id: IT-IAM-06
title: Passwords, Identity and Access Management
owner: IT Security
version: 6.0
effective: 2026-05-01
---

## 1. Single sign-on and MFA

All business applications are accessed through single sign-on (SSO). Multi-factor authentication (MFA) is mandatory for SSO, VPN, email and administrative consoles. The approved second factor is the company authenticator app or a hardware security key; SMS one-time codes are not permitted.

## 2. Password requirements

Passwords must be at least 14 characters and are checked against a breach list at the time of change. Standard user passwords do not expire on a fixed schedule and only need to change when there is evidence of compromise. Privileged and administrative accounts must rotate passwords every 90 days.

## 3. Password managers and storage

Credentials must be stored in the approved password manager. Writing passwords on paper, in spreadsheets, in notes apps or in chat messages is prohibited. Passwords must never be shared between colleagues; shared accounts are not permitted except for break-glass accounts held by IT Security.

## 4. Requesting access

Access to a new application is requested through the IT helpdesk using the "Access request" category. The request needs the reporting manager's approval and, for finance and HR systems, the system owner's approval. Standard requests are provisioned within 1 business day; requests needing a new licence take up to 5 business days.

## 5. Least privilege and access reviews

Access is granted on the least-privilege principle and is time-bound for temporary projects. Application owners review access every quarter and remove entitlements that are no longer needed. Privileged access is reviewed monthly.

## 6. Shared and service accounts

Service accounts are owned by a named engineer, stored in the secrets vault and rotated every 90 days. Interactive login with a service account is prohibited.

## 7. Suspicious activity

Suspected credential compromise must be reported to IT Security immediately through the helpdesk with priority P1. IT Security resets credentials, revokes sessions and reviews sign-in logs within 4 hours.

## 8. Offboarding

All access is revoked within 4 hours of an employee's last working day, or immediately for terminations. The manager confirms the revocation with IT.
