"""Optional Indic Parler-TTS engine. Model access must be accepted by the operator.
No requests to hosted inference providers; synthesis runs on the operator's machine.
"""
import argparse, json, pathlib, re
MODEL="ai4bharat/indic-parler-tts"
# Preserve the original app's 0–17 selection indices; map to documented model speakers.
VOICES=[
 ("Thoma","en-IN","natural conversation"),("Mary","en-IN","warm conversation"),
 ("Dinesh","en-IN","measured narration"),("Meera","en-IN","gentle narration"),
 ("Rohit","hi-IN","natural conversation"),("Divya","hi-IN","natural conversation"),
 ("Aman","hi-IN","dramatic delivery"),("Rani","hi-IN","warm narration"),
 ("Suresh","kn-IN","natural conversation"),("Anu","kn-IN","natural conversation"),
 ("Kavitha","ta-IN","natural conversation"),("Jaya","ta-IN","natural conversation"),
 ("Prakash","te-IN","natural conversation"),("Lalitha","te-IN","natural conversation"),
 ("Harish","ml-IN","natural conversation"),("Anjali","ml-IN","natural conversation"),
 ("Sunita","mr-IN","natural conversation"),("Aditi","bn-IN","natural conversation")
]
OLD=["Arjun","Meera","Dev","Ananya","Amit","Priya","Vikram","Kavya","Kiran","Nandini","Surya","Divya","Ravi","Sravya","Arun","Lakshmi","Aditi","Riya"]
def choose(voice_style,lang):
    name=str(voice_style or "").split(" · ")[0]
    for i,(speaker,locale,style) in enumerate(VOICES):
        if locale==lang and name==speaker:return i
    if name in OLD and VOICES[OLD.index(name)][1]==lang:return OLD.index(name)
    return next((i for i,v in enumerate(VOICES) if v[1]==lang),0)
def description(index):
    speaker,locale,style=VOICES[index]
    accent=" Indian English accent," if locale=="en-IN" else ""
    return f"{speaker} speaks with a{accent} {style}, at a moderate pace, with very clear close-recorded audio and no background noise."
class IndicVoiceEngine:
    def __init__(self,device="cpu"):
        import torch
        from parler_tts import ParlerTTSForConditionalGeneration
        from transformers import AutoTokenizer
        self.torch=torch
        self.device=device
        self.model=ParlerTTSForConditionalGeneration.from_pretrained(MODEL).to(device).eval()
        self.tokenizer=AutoTokenizer.from_pretrained(MODEL)
        self.description_tokenizer=AutoTokenizer.from_pretrained(self.model.config.text_encoder._name_or_path)
    def synthesize(self,text,index,path):
        import numpy as np
        import soundfile as sf
        if not text.strip():raise ValueError("Empty dialogue")
        if not 0<=index<len(VOICES):raise ValueError("Invalid voice")
        # Split long text without dropping words. The model detects text language,
        # so the input script must already be written in the intended language.
        chunks=[]; current=[]
        for token in text.split():
            current.append(token)
            if len(current)>=35 or (len(current)>=10 and token.endswith((".", "?", "!", "।"))):
                chunks.append(" ".join(current));current=[]
        if current:chunks.append(" ".join(current))
        caption=self.description_tokenizer(description(index),return_tensors="pt").to(self.device)
        audio=[]
        for chunk in chunks:
            prompt=self.tokenizer(chunk,return_tensors="pt").to(self.device)
            with self.torch.inference_mode():
                result=self.model.generate(input_ids=caption.input_ids,attention_mask=caption.attention_mask,prompt_input_ids=prompt.input_ids,prompt_attention_mask=prompt.attention_mask)
            waveform=result.detach().cpu().numpy().reshape(-1)
            if waveform.size==0 or not np.isfinite(waveform).all():raise RuntimeError("Invalid generated speech")
            audio.append(waveform)
        sr=self.model.config.sampling_rate
        silence=np.zeros(int(sr*.18),dtype=np.float32)
        output=np.concatenate([np.concatenate([part,silence]) for part in audio])
        sf.write(str(path),output,sr)
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--list",action="store_true")
    p.add_argument("--voice",type=int,default=0)
    p.add_argument("--text")
    p.add_argument("--out",type=pathlib.Path,default=pathlib.Path("voice.wav"))
    p.add_argument("--device",choices=["cpu","cuda"],default="cpu")
    args=p.parse_args()
    if args.list:
        print(json.dumps([dict(index=i,speaker=v[0],locale=v[1],style=v[2]) for i,v in enumerate(VOICES)],ensure_ascii=False,indent=2));return
    if args.text is None or not 0<=args.voice<len(VOICES):p.error("Supply --text and a voice index from 0 to 17.")
    IndicVoiceEngine(args.device).synthesize(args.text,args.voice,args.out)
if __name__=="__main__":main()
