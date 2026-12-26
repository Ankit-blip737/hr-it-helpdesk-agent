---
doc_id: IT-NET-08
title: VPN and Remote Access
owner: IT Infrastructure
version: 3.6
effective: 2026-03-20
---

## 1. When the VPN is required

The VPN is required whenever an employee works outside a company office network and needs access to internal applications, source code, databases or the admin consoles. Public websites and email do not need the VPN.

## 2. Getting the VPN client

The VPN client is available in the self-service portal under "Network tools". Installation takes about 5 minutes and requires the device to be MDM-compliant. Employees on a personal device cannot install the client; personal devices are not permitted on the corporate VPN.

## 3. Signing in

Sign in with the company SSO account and approve the MFA prompt in the authenticator app. A session lasts 12 hours. If the MFA prompt does not appear, check that the phone has network access, then retry once; repeated failures should be raised as a helpdesk ticket under the "Network" category.

## 4. Split tunnelling

Split tunnelling is disabled. All traffic from a connected device routes through the corporate gateway, including personal browsing, so employees should disconnect when not working.

## 5. Common problems

- "Authentication failed": the SSO password may have expired or the MFA device may have been reset. Reset the password in the self-service portal.
- "Gateway unreachable": check the local internet connection first, then try a different network. If the problem continues for more than 15 minutes, raise a P2 ticket.
- Slow performance: disconnect other VPN sessions, and note that video calls are not optimised over the VPN; use the web client for meetings instead.

## 6. Support and SLA

VPN access requests and faults are handled by IT Infrastructure under the "Network" ticket category. A new VPN request is provisioned within 1 business day. A VPN outage affecting more than 10 employees is treated as a P1 incident.

## 7. Security rules

Do not connect to the VPN from public kiosks, internet cafes or shared computers. Report an unexpected VPN connection notification to IT Security immediately: it may indicate that someone else is using the account.
