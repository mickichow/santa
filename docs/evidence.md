# Fictional evidence for the README demo

These synthetic observations describe one example build in an isolated test environment. They do not represent an actual customer record, CI run or release.

## Settings readback

A fresh test account began with weekly summaries and delivery alerts both on. In Notification settings the tester turned off only weekly summaries and saved. After signing in again, the saved values were as follows.

| Preference | Expected | Observed |
| --- | --- | --- |
| Weekly summaries | Off | Off |
| Delivery alerts | On | Off |

## Coverage

The build check passed. A screenshot showed the weekly switch off immediately after saving. No message events were generated and no test inbox was inspected. There is no merge or deployment evidence.
