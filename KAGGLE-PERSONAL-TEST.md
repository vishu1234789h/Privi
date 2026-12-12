# Personal GPU test (founder only)

This experimental path uses official Kaggle CLI kernels push/status/output. It is NOT for commercial or third-party workloads. Private scripted tests use Wan2.1 T2V 1.3B, 288×512, 16 fps, silent 15 or 240 seconds. No identity/voice/lip sync guarantee. The full film provider remains separate.

Operator setup: install the official Kaggle CLI (pip install kaggle) and FFprobe in the web service environment. Set KAGGLE_USERNAME and KAGGLE_API_TOKEN (or KAGGLE_KEY) in Render secrets, never in source. Set PRIVI_KAGGLE_PERSONAL_ENABLED=1 only after personal-use authorization, API access, private kernel GPU and Internet access have been verified. The app gates this panel to the verified founder; no customer credentials needed. No purchases. The existing Render build must install Kaggle CLI before the feature becomes available.

The web service submits in a thread, uses HMAC owner-bound receipts, polls the private kernel and automatically retrieves and validates outputs. Kaggle retains remote output; local downloaded cache is temporary and is re-fetched on restart when the receipt is retained. Remote status is real; live shot counts are not exposed by this implementation. No cross-session partial shot resume, durable multi-job queue, private Supabase archive, automatic cancellation, or real model acceptance yet. Do not enable for customers. Test a 15-second clip before attempting four minutes. No full-film provider or paid fallback is provisioned.

Contract test: PYTHONPATH=. python tests/kaggle_personal.py (mocked CLI only).
