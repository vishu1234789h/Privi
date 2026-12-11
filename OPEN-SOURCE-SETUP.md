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
