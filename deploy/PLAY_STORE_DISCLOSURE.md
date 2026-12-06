# Google Play Store & Privacy Compliance Disclosures

## 1. Sensitive Android Permissions (Child App: `com.yazh.child`)
| Permission / API | Justification for Play Console |
| :--- | :--- |
| `PACKAGE_USAGE_STATS` (`UsageStatsManager`) | Core parental-control feature: detects foreground restricted apps and reports aggregated daily foreground minutes to the parent dashboard. No message/screen content is ever read. |
| `SYSTEM_ALERT_WINDOW` | Displays the Earn-to-Unlock task gate when a restricted app is opened without an active parent-approved unlock grant. |
| `FOREGROUND_SERVICE_SPECIAL_USE` (`parental_control_app_lock`) | Keeps the continuous parental screen-time lock monitor active with a persistent notification. |
| `BIND_DEVICE_ADMIN` (`ChildDeviceAdminReceiver`) | Prevents accidental uninstall and notifies parents immediately if device-admin protection is disabled. |
| `ACTIVITY_RECOGNITION` | Optional step-count verification for parent-approved exercise tasks. |
| `QUERY_ALL_PACKAGES` | Lists installed launchable apps so parents can select which apps are `always_locked`, `earn_to_unlock`, or `always_allowed`. |

*(Note: `AccessibilityService` is intentionally **not** used in this build to avoid Play Store Accessibility policy rejection.)*

## 2. COPPA / GDPR-K / India DPDP Controls Implemented
* Verifiable parental consent tracked in `consents` table (`GET/POST /api/v1/children/{id}/consents`).
* Parent data portability export (`GET /api/v1/children/{id}/export`) and full cascade deletion (`DELETE /api/v1/children/{id}`).
* Photo evidence encrypted at rest using Fernet (`AES-128-CBC + HMAC-SHA256`) and purged automatically with voice transcript references via `run_retention_cleanup`.
* Zero advertising SDKs; no training on child voice or photo data.
