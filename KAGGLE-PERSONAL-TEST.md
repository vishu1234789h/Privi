# PRIVI short drama beta

Sign in with the verified owner account. Choose **Explore The Last Train** for an original 48-shot mystery or write dialogue in the studio. Each line starts with a character name and a colon. Select a portrait and an English voice for each actor. Open Scenes to attach a short voice file or use the installed Android speech option. Enable transfer of the clips to use them. Non-English dialogue needs an attached clip for each line. Switch English subtitles off for Indic scripts.

Choose **15 sec** for three sampled shots, **1 min** for twelve shots or **4 min** for 48. Longer cuts preserve all dialogue and fill extra slots with action. Check the consent statement before sending. Audio mode applies Wav2Lip to moving shots of fictional speakers. Midnight is an optional original score. Full renders depend on Kaggle internet, GPU availability, session limits, model access, and face detection. Reference guidance cannot guarantee consistent identity. The 288 × 512 MP4 output is experimental and for personal, noncommercial testing only. No paid or public render fallback is enabled.

The Android app and web studio share the Render origin. The **My renders** control uses local signed receipts. Render can recover an active in-memory job after sign-in. After a restart, the browser receipt can recover the job from the private Kaggle account while the notebook and output still exist. The service only caches the latest validated MP4. Save finished films to the device. A lost receipt after a server restart cannot be reconstructed automatically.

## Runtime

The web service needs the Kaggle CLI, FFmpeg with libopus, and FFprobe. Set KAGGLE_API_TOKEN (the authenticated account name is read automatically) or a legacy KAGGLE_USERNAME and KAGGLE_KEY pair, PRIVI_OWNER_TOKEN (at least 24 characters), and PRIVI_KAGGLE_PERSONAL_ENABLED=1 in Render secrets. Keep the existing Supabase account setup. The startup account check only requests one entry of the owner's kernel list and discards its contents. It never creates a job. No CPU video fallback runs on Render. The private script uses Wan 2.1 VACE with supplied built-in portraits or Wan 2.1 T2V without references. Only user-confirmed submissions allocate compute. Delete private scripts on Kaggle when no longer needed.

Run python3 tests/kaggle_personal.py and node tests/cinema-smoke.mjs with Playwright Chromium installed. These check contracts. A successful provider render and visual inspection remain separate acceptance steps.
