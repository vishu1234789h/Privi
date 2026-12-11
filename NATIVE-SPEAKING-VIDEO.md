# Native speaking movie pilot (V35)

This is a real audio-conditioned inference path, not the photo storyboard or Three.js renderer. It supports one to six short single-speaker shots, HD bundled fictional identity references, the existing Indic Parler-TTS voice mapping, Wan2.2 S2V-14B and final H.264/AAC MP4. It does not yet generate new cast candidates, solve multi-character identity continuity or provide a fully directed action film.

## Operator release gate

The website exposes the native panel only to a verified founder when both the API environment flag and private database flag are enabled. Both default to closed. Do not enable until a real generated speaking clip is reviewed.

1. Provision an operator-managed Linux inference host and pinned, licensed Wan2.2 S2V checkpoint and Indic Parler-TTS environment. Confirm actual available VRAM/compute and local weights. No automated purchase.
2. Test `native_speaking_movie.py` with a non-customer fixture: one approved fictional HD character and 1–160 characters of dialogue. Inspect mouth motion, blinking, identity, audio coverage and actual moving frames. No slideshow substitution.
3. Run the checked-in disposable PostgreSQL and API tests. Apply database/011_native_speaking_video.sql and database/012_native_video_storage.sql to the existing project using a reviewed migration.
4. Provision private Supabase Storage bucket `privi-native-renders` with video/mp4 and 50 MiB object limit (or lower after benchmarking). Use private worker-only S3 credentials; never place secrets in the browser or repository.
5. Provision a least-privilege database login for the existing privi_render_worker role, scoped to the worker functions. Set PRIVI_WORKER_DATABASE_URL, PRIVI_WORKER_BUCKET=privi-native-renders and PRIVI_WORKER_S3_ENDPOINT in the worker environment.
6. Start worker.py with --wan pointing to the pinned Wan checkout, --weights and --s2v-weights pointing to the installed model directory, appropriate voice device and max-output-bytes of 52428800. Native workers claim only native jobs; legacy workers claim only legacy jobs.
7. Provide a pre-authorized founder render allowance and validate storage permissions. Only then enable PRIVI_NATIVE_VIDEO_ENABLED=1 on the web service and the private native_video_config flag.
8. Sign in from PRIVI, create one to six speaking shots, approve built-in HD portraits, and open the final review panel. Generate speaking movie -> status -> playback -> download. No customer CLI, upload of local rendering packages, external website or manual tool handoff.
9. Disable the flags before changing models or worker configuration. Preserve completed private results and verify authorization before release.

The CI contracts use synthetic or mock fixtures; they do not execute S2V inference. Do not represent them as cinematic quality validation.
