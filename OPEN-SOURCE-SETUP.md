# PRIVI open-source production options

The online cinema remains on free Render hosting. It does not run large AI models or accept payments. The optional local runner connects saved story projects to open-source video and voice engines on your own machine. No keys or recordings belong in this public repository.

## Realistic video and personal voice
1. Open the live film studio, choose a cast and write the story. Click Save project file.
2. Install Wan2.2 and download Wan2.2-TI2V-5B weights using the official instructions at https://github.com/Wan-Video/Wan2.2 . The documented 720p configuration needs a GPU with at least 24 GB VRAM. Install FFmpeg and ffprobe.
3. For your own voice, install Chatterbox using https://github.com/resemble-ai/chatterbox in a compatible Python environment. Record a clean voice sample that you have permission to use. The runner supports English or Hindi; other languages are not implemented in this adapter.
4. Export a shot plan first:
   python local-ai/render_film.py privi-story.json
5. For a short test project (no more than 3 planned shots by default):
   python local-ai/render_film.py privi-story.json --render --wan /path/to/Wan2.2 --weights /path/to/Wan2.2-TI2V-5B --voice /path/to/own-voice.wav --consent --language en
6. Inspect privi_output/privi-cinematic.mp4. Optional --reference-image points to an authorized fictional character image. Character consistency is not guaranteed; short clips may loop to match narration. Film length is determined by generated shots/narration, not the selected target duration. Long films need substantially more GPU time and manual shot review. Increase --max-shots only after checking capacity. The integration is untested with actual models; use separate compatible environments if dependencies conflict. Model downloads and local hardware/electricity may cost money.

## Persistent membership database
Connect a dedicated free Supabase project. Apply database/001_memberships.sql to a new empty project. It creates customer-isolated payment requests and memberships and an atomic, service-role-only approval function. Do not run on an unrelated project. Free projects may pause after inactivity. Before payments can be accepted, configure and test customer authentication, server-side RPC integration, owner-only approval, actual bank-credit matching, private media streaming, backups, refund handling, and privacy/terms. The migration alone does not activate payments. Never store service keys, personal voice samples, or transaction data in GitHub. Do not accept payments until the paid content is available and the complete flow is verified.


## Named Indian speech and soundtrack (V12)

The optional local runner now supports 18 documented named Indic Parler-TTS speaker choices. Accept the access conditions at https://huggingface.co/ai4bharat/indic-parler-tts using your own Hugging Face account, authenticate locally using the official Hugging Face CLI, and install the library following that model card. Never commit your token. For actual synthesis, use a compatible machine; do not install the model on the free Render service. Write dialogue in its intended language; no automatic translation.

List available options without loading model weights:

    python local-ai/indic_voices.py --list

Local synthesis example (requires model access and dependencies):

    python local-ai/indic_voices.py --voice 4 --text "नमस्ते, यह मेरी कहानी है।" --out voice.wav

Use a saved guided movie plan and your installed Wan model:

    python local-ai/render_film.py privi-movie-plan.json --render --wan /path/to/Wan2.2 --weights /path/to/weights --indic --bgm /path/to/licensed-music.wav --max-shots 12

The 12-shot cap is an example, not a guaranteed one-minute movie. For a longer plan explicitly adjust the compute cap. The renderer uses each scene's saved voice index, renders clips, and mixes an optional soundtrack. It does not guarantee lip-sync, actor identity or exact movie length. The web app still uses device speech previews and illustrated storyboard export; this runner has not been executed against the actual model weights in the hosted environment. No paid services are enabled.

## V32 realistic cast and scene workflow

The public web/Android studio does not perform GPU inference. The realistic workflow is an explicit local-workstation handoff.

1. Choose a visual style in Step 1 and define the cast. Use **Download AI cast plan** in Step 3.
2. On a trusted workstation with the approved SDXL model installed, generate four image candidates per character:

       python local-ai/generate_cast.py privi-cast-plan.json --model /models/sdxl --out cast-options --count 4

3. Import the corresponding images into each character's realistic candidate selector. Approve one reference per character. Review and download **Download realistic movie package**. Keep this package private: it contains the approved images, story, voice selections and scene plan.
4. Install Pillow and import the package in a fresh directory:

       python local-ai/import_package.py privi-realistic-package.json --out approved-movie

5. Plan scene keyframes, without inference, before spending compute:

       python local-ai/generate_keyframes.py approved-movie/movie-plan.json --references approved-movie/scene-references.json --out keyframe-plan --max-shots 48

6. On a workstation with a compatible local SDXL/IP-Adapter installation, run the keyframe generator with --model and --adapter pointing to approved model directories (including the compatible image encoder). Review every generated frame. Multi-character scenes or scenes without a suitable reference must be composed and approved manually; the script does not claim consistency for them.
7. Edit the resulting scene-references.json so that each shot points to an approved cinematic keyframe, rather than a close-up portrait. Then use the existing local Wan renderer:

       python local-ai/render_film.py approved-movie/movie-plan.json --scene-references approved-keyframes/scene-references.json --wan /opt/Wan2.2 --weights /models/Wan2.2-TI2V-5B --render --indic --out movie-output --max-shots 48 --resume

8. Inspect the actual output, dialogue, shot continuity and identity. Professional lip sync is not yet integrated. Never send private images or voice samples to the public Git repository. No live checkout or online GPU endpoint is enabled.

The model adapters require compatible dependencies and model licensing review. Local inference has not been executed by the CI workflow; the automated tests exercise the local package and planning contracts, not generated-image quality.
