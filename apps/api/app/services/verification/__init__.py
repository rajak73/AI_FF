"""Identity verification (EPIC 2, P3): liveness + face-embedding dedupe
(US-2.1/US-2.2) and institutional-email verification (US-2.3).

`provider` holds the `FaceProvider` abstraction (dev implementation only in
this phase); `service` holds the flow logic used by the verification router.
"""
