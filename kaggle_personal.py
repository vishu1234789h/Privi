"""Founder-only, personal/noncommercial GPU test provider. No paid fallback."""
import sys, base64, hashlib, hmac, json, os, pathlib, re, shutil, subprocess, tempfile, threading, time, uuid
ROOT=pathlib.Path(__file__).resolve().parent
MODEL="Wan-AI/Wan2.1-VACE-1.3B-diffusers"
LIMIT=50*1024*1024
LOCK=threading.RLock()
JOBS={}
class Error(Exception):
    def __init__(self,status,message):self.status=status;super().__init__(message)
HANDLE=re.compile(r"[a-z0-9_-]{2,40}")
HANDLE_LOCK=threading.Lock()
_authenticated_name=""
_last_lookup=0.0
_lookup_state="not_checked"

def credentials():
    """Build a restricted subprocess environment without passing Render, Supabase or owner secrets."""
    env={k:v for k,v in os.environ.items() if k in ("PATH","HOME","LANG","LC_ALL","SSL_CERT_FILE","REQUESTS_CA_BUNDLE")}
    token=os.getenv("KAGGLE_API_TOKEN","").strip().strip('"').strip("'")
    user=os.getenv("KAGGLE_USERNAME","").strip().lower()
    key=os.getenv("KAGGLE_KEY","").strip()
    if token.startswith("KAGGLE_API_TOKEN="):
        token=token.split("=",1)[1].strip().strip('"').strip("'")
    if token.startswith("{"):
        try:
            entry=json.loads(token)
            if isinstance(entry,dict):
                if isinstance(entry.get("username"),str):user=entry["username"].lower().strip()
                if isinstance(entry.get("key"),str):key=entry["key"].strip()
                token=entry["token"].strip() if isinstance(entry.get("token"),str) else ""
        except ValueError:pass
    if re.fullmatch(r"[0-9a-fA-F]{32}",token):
        key,token=token,""
    if not token and key.startswith("KGAT_"):
        token,key=key,""
    if token:
        # A token carries its own identity. A display name or email can conflict with the CLI.
        env["KAGGLE_API_TOKEN"]=token
    elif key:
        env["KAGGLE_KEY"]=key
        if HANDLE.fullmatch(user):env["KAGGLE_USERNAME"]=user
    return env

def username():
    return _authenticated_name or credentials().get("KAGGLE_USERNAME") or os.getenv("KAGGLE_USERNAME","").strip().lower()

def resolve_account():
    """Use Kaggle's own authenticated account. Never echo or store raw CLI output."""
    global _authenticated_name,_last_lookup,_lookup_state
    env=credentials()
    if not env.get("KAGGLE_API_TOKEN"):
        _lookup_state="legacy"
        return
    with HANDLE_LOCK:
        if _authenticated_name or (_last_lookup and time.monotonic()-_last_lookup<90):return
        _last_lookup=time.monotonic()
        _lookup_state="pending"
        check=("from kaggle import api\n"
               "if not getattr(api,'_authenticated',False): api.authenticate()\n"
               "if api.get_config_value('username'):print('PRIVI_ACCOUNT='+api.get_config_value('username'))")
        try:
            result=subprocess.run([sys.executable,"-c",check],env=env,capture_output=True,text=True,timeout=18)
            found=re.search(r"^PRIVI_ACCOUNT=([a-z0-9_-]{2,40})$",result.stdout,re.I|re.M)
            if not result.returncode and found:
                _authenticated_name=found[1].lower()
                _lookup_state="verified"
            else:
                _lookup_state="token_rejected" if env["KAGGLE_API_TOKEN"].startswith("KGAT_") else "token_format"
        except (OSError,subprocess.TimeoutExpired):
            _lookup_state="unavailable"

def readiness():
    # Return only non-secret prerequisite booleans to the verified founder.
    return {
        "enabled": os.environ.get("PRIVI_KAGGLE_PERSONAL_ENABLED","").strip()=="1",
        "username_valid": bool(HANDLE.fullmatch(username())) and _lookup_state not in ("token_rejected","token_format"),
        "token_present": bool(credentials().get("KAGGLE_API_TOKEN") or credentials().get("KAGGLE_KEY")),
        "owner_signing_ready": len(os.environ.get("PRIVI_OWNER_TOKEN",""))>=24,
        "cli_installed": bool(shutil.which("kaggle")),
        "ffprobe_installed": bool(shutil.which("ffprobe")),
        "ffmpeg_installed": bool(shutil.which("ffmpeg")),
    }
def available():
    return all(readiness().values())
def key():return os.environ["PRIVI_OWNER_TOKEN"].encode()
def receipt(uid,rid,seconds,mode="silent"):
    suffix=":dialogue" if mode=="dialogue" else ""
    msg=f"{uid}:{rid}:{seconds}{suffix}".encode()
    return f"{rid}.{seconds}."+("d." if mode=="dialogue" else "")+hmac.new(key(),msg,hashlib.sha256).hexdigest()
def identify(uid,value):
    if not isinstance(value,str):raise Error(400,"Invalid test receipt.")
    m=re.fullmatch(r"([0-9a-f]{32})\.(15|60|240)\.(d\.)?([0-9a-f]{64})",value)
    if not m:raise Error(400,"Invalid test receipt.")
    rid,seconds=m.group(1),int(m.group(2))
    if not hmac.compare_digest(value,receipt(uid,rid,seconds,"dialogue" if m.group(3) else "silent")):raise Error(403,"Invalid test receipt.")
    return rid,seconds
def receipt_mode(value):
    return "dialogue" if value.split(".")[2]=="d" else "silent"
def kernel(uid,rid,mode="silent"):
    tag=hmac.new(key(),uid.encode(),hashlib.sha256).hexdigest()[:10]
    return username()+"/pv-"+tag+"-"+rid+("-d" if mode=="dialogue" else "")
def call(*args,timeout=25):
    # Only Kaggle's own CLI receives its credentials. No shell, no raw output in HTTP.
    env=credentials()
    try:
        p=subprocess.run(["kaggle", "kernels",*args],env=env,capture_output=True,text=True,timeout=timeout)
    except (OSError,subprocess.TimeoutExpired):raise Error(503,"Kaggle request unavailable or timed out. Check status before retrying.")
    # CLI versions differ in which stream carries API errors. Never echo a raw response.
    detail=p.stderr+"\n"+p.stdout
    if p.returncode or (args[0]=="push" and re.search(r"kernel push error",detail,re.I)):
        if re.search(r"\b429\b|quota|too many requests|accelerator limit",detail,re.I):
            raise Error(429,"Kaggle's free quota or request limit was reached. Check the existing job before retrying.")
        if re.search(r"\b404\b|kernel not found|notebook not found",detail,re.I):
            raise Error(404,"Kaggle could not find the job.")
        if args[0]=="status" and re.search(r"no notebook has this slug|kernels\.get|\b403\b",detail,re.I):
            raise Error(403,"Kaggle cannot see this job. Verify the configured account and token.")
        if re.search(r"\b40[13]\b|unauthori[sz]ed|invalid token|authentication|credentials|access denied",detail,re.I):
            raise Error(401,"Kaggle rejected the account or token. Check the private GPU settings on Render.")
        if re.search(r"phone verif|verify your phone",detail,re.I):
            raise Error(422,"Kaggle requires account verification for GPU access.")
        if re.search(r"kernel push error|internet.*disabled|accelerator.*unavailable",detail,re.I):
            raise Error(422,"Kaggle rejected the private GPU script. Check GPU and internet access.")
        raise Error(503,"Kaggle did not confirm the request. Refresh status before submitting again.")
    return p.stdout

def account_check():
    # A read-only account request. No kernel is created or GPU allocated.
    call("list","--mine","--page-size","1",timeout=18)

def startup_check():
    if readiness()["enabled"] and readiness()["cli_installed"]:
        resolve_account()
        print("PRIVI GPU account lookup "+_lookup_state,flush=True)
    missing=[k for k,v in readiness().items() if not v]
    if missing:
        print("PRIVI GPU missing settings "+" ".join(missing),flush=True)
        return
    try:
        account_check()
        print("PRIVI GPU account list successful, inference untested",flush=True)
    except Error as e:
        print("PRIVI GPU account list unavailable status="+str(e.status),flush=True)

def owner_diagnostics():
    if readiness()["enabled"] and readiness()["cli_installed"] and _lookup_state not in ("verified","legacy","pending"):
        resolve_account()
    return {"checks":readiness(),"account_state":_lookup_state}

def remote_status(ref):
    result=call("status",ref)
    # Match the actual status, never a word in the slug, warning or failure detail.
    match=re.search(r'has status\s+["\']?(?:KernelWorkerStatus\.)?([A-Za-z_]+)',result,re.I)
    if not match:
        match=re.fullmatch(r'\s*["\']?(?:KernelWorkerStatus\.)?([A-Za-z_]+)["\']?\s*',result,re.I)
    states={"complete":"output_ready","completed":"output_ready","error":"failed","failed":"failed",
            "canceled":"cancelled","cancelled":"cancelled","pending":"queued","submitted":"queued",
            "queued":"queued","running":"running","starting":"queued","cancel_requested":"running"}
    if not match or match[1].lower() not in states:
        raise Error(502,"Unrecognized Kaggle execution status. Refresh to check the same job.")
    return states[match[1].lower()]

VOICES=set("af_heart af_bella af_nicole af_sarah af_sky af_nova am_adam am_echo am_eric am_fenrir am_liam am_michael am_onyx am_puck bf_emma bf_lily bm_daniel bm_george".split())
PORTRAIT=re.compile(r"(hd|sfhq)([1-8])")
ENGLISH=("en-IN","en-US","en-GB")

def clean(value,n):
    return value.strip()[:n] if isinstance(value,str) else ""

def choices(plan,seconds):
    if seconds not in (15,60,240) or not isinstance(plan,dict):
        raise Error(400,"Choose 15 seconds, one minute or four minutes.")
    scenes=plan.get("scenes")
    actors=plan.get("characters")
    if not isinstance(scenes,list) or not 1<=len(scenes)<=48 or not isinstance(actors,list) or not 1<=len(actors)<=8:
        raise Error(400,"Use 1–48 scenes and 1–8 fictional characters.")
    if any(not isinstance(v,dict) for v in scenes+actors):
        raise Error(400,"Invalid screenplay.")
    if any(v.get("referenceAttached") for v in scenes+actors):
        raise Error(400,"Choose a built-in fictional portrait. Remove uploaded photo references before rendering.")
    names=[clean(a.get("name"),60).casefold() for a in actors]
    if not all(names) or len(set(names))!=len(names) or any(len(a["name"])>60 for a in actors):
        raise Error(400,"Give each actor a distinct name.")
    for a in actors:
        if a.get("photoPreset") and not PORTRAIT.fullmatch(str(a["photoPreset"])):
            raise Error(400,"Select one of the built-in HD or AI portraits for this render.")
    return scenes,actors

def shot_for(plan,scene,actors,index,line="",attachment=None):
    action=clean(scene.get("text"),760)
    if not action:raise Error(400,"Describe an action in each scene.")
    actor=next((a for a in actors if a["name"]==scene.get("speaker")),None)
    if line and actor is None:raise Error(400,"Choose a cast member for every spoken line.")
    # Use the first character named in an action. Do not default every reaction to the lead.
    if actor is None:
        actor=min(actors,key=lambda a:action.casefold().find(a["name"].casefold()) if a["name"].casefold() in action.casefold() else len(action)+1)
    preset=actor.get("photoPreset") or ""
    attrs=("clothes","notes","build") if preset else ("age","face","skin","eyes","hair","build","clothes","notes")
    description=", ".join(clean(actor.get(k),140) for k in attrs if clean(actor.get(k),140))
    direction=("Tight chest-up shot of a single speaker looking just off camera. Entire face and mouth in view throughout. "
               "Small expressive movements, natural blinking, unobstructed lips. One continuous take." if line else
               "Continuous real movement, no speaking. "+clean(scene.get("shot"),90))
    prompt=". ".join(v for v in (
        "Vertical live-action short drama, realistic skin and practical light",
        clean(plan.get("genre"),60),clean(plan.get("visualStyle"),80),
        "Match the supplied character's face and hair" if preset else "",
        actor["name"][:60],description,clean(scene.get("background"),120),
        clean(scene.get("detail"),230),direction,action) if v)
    voice=clean(actor.get("neuralVoice"),30)
    if voice not in VOICES:
        voice=["am_michael","af_heart","am_adam","af_bella"][actors.index(actor)%4]
    return {"prompt":prompt,"line":line,"voice":voice,"portrait":preset,
            "scene":index,"speaker":actor["name"][:60],"attachment":attachment}

def silent_shots(plan,seconds):
    scenes,actors=choices(plan,seconds)
    count=seconds//5
    if seconds!=15 and len(scenes)>count:raise Error(400,"The actions exceed the selected duration. Choose a longer cut.")
    shots=[]
    for i in range(count):
        idx=i*len(scenes)//count
        shot=shot_for(plan,scenes[idx],actors,idx)
        shot["prompt"]+=". "+("Establish the location","Gently track the movement","Hold on the character's reaction")[i%3]
        shots.append(shot)
    return shots

def plan_shots(plan,seconds):
    return [shot["prompt"] for shot in silent_shots(plan,seconds)]

def dialogue_shots(plan,seconds,attached=()):
    scenes,actors=choices(plan,seconds)
    beats=[]
    for i,scene in enumerate(scenes):
        line=scene.get("voiceLine","")
        if not isinstance(line,str) or len(line)>1000:raise Error(400,"Invalid dialogue.")
        line=line.strip()
        if i in attached and not line:raise Error(400,"Only attach speech to a scene with dialogue.")
        if line and i not in attached:
            if plan.get("lang") not in ENGLISH or not re.fullmatch(r"[\x20-\x7e\u2018\u2019\u201c\u201d\u2013\u2014]+",line):
                raise Error(400,f"Scene {i+1} needs an attached voice clip. Generate or attach its spoken line in Scenes.")
        words=line.split()
        chunks=[line] if i in attached else ([" ".join(words[j:j+9]) for j in range(0,len(words),9)] or [""])
        for chunk in chunks:
            if len(chunk)>125:raise Error(400,f"Shorten the line in scene {i+1}.")
            beats.append(shot_for(plan,scene,actors,i,chunk,i if i in attached else None))
    slots=seconds//5
    if seconds==15:beats=[b for b in beats if b["line"]][:slots]
    if not any(b["line"] for b in beats):raise Error(400,"Add a line like Arjun: Where is the train? Or choose silent motion.")
    if len(beats)>slots:raise Error(400,f"This script needs {len(beats)} shots. There is room for {slots}. Shorten it or choose a longer cut.")
    out=[]
    coverage=("Hold on a subtle change of expression","Follow the character's gaze","Slow dolly inward","Medium tracking shot")
    for i,b in enumerate(beats):
        out.append(b)
        extra=(i+1)*(slots-len(beats))//len(beats)-i*(slots-len(beats))//len(beats)
        for j in range(extra):
            reaction=shot_for(plan,scenes[b["scene"]],actors,b["scene"])
            reaction["prompt"]+=". Silent reaction, mouth closed. "+coverage[(i+j)%len(coverage)]
            out.append(reaction)
    return out

def attachments(body,plan):
    # Accept only little-endian mono PCM samples at 16 kHz. No file paths or input containers.
    items=body.get("speech",{})
    if not isinstance(items,dict) or len(items)>48:raise Error(400,"Invalid speech attachments.")
    if items and body.get("audio_consent") is not True:raise Error(400,"Confirm transfer of the attached dialogue first.")
    valid={}
    for key,raw in items.items():
        if not re.fullmatch(r"0|[1-9][0-9]?",key) or int(key)>=len(plan["scenes"]) or not isinstance(raw,str) or len(raw)>213336:
            raise Error(400,"Invalid dialogue attachment.")
        try:
            pcm=base64.b64decode(raw,validate=True)
            if not 3200<=len(pcm)<=160000 or len(pcm)%2:raise ValueError()
        except ValueError:raise Error(400,"Use a voice clip between 0.1 and 5 seconds.")
        valid[int(key)]=pcm
    return valid

def encode_voice(pcm):
    try:
        data=subprocess.run(["ffmpeg","-nostdin","-v","error","-f","s16le","-ar","16000","-ac","1","-i","pipe:0",
                             "-c:a","libopus","-b:a","20k","-application","voip","-f","ogg","pipe:1"],
                            input=pcm,check=True,capture_output=True,timeout=8).stdout
        if not data.startswith(b"OggS") or len(data)>32000:raise ValueError()
    except (ValueError,OSError,subprocess.SubprocessError):
        raise Error(503,"Dialogue compression failed. Check FFmpeg Opus support.")
    return base64.b64encode(data).decode("ascii")

def bundled_assets(shots,score):
    data={}
    for s in shots:
        preset=s.get("portrait")
        if not preset or preset in data:continue
        kind,num=PORTRAIT.fullmatch(preset).groups()
        name=f"cast-hd-{num}-thumb.jpg" if kind=="hd" else f"cast-{num}.jpg"
        data[preset]=base64.b64encode((ROOT/"public"/name).read_bytes()).decode("ascii")
    if score:data["score"]=base64.b64encode((ROOT/"public"/"midnight.mp3").read_bytes()).decode("ascii")
    return data

def package(folder,ref,rid,seconds,prompts,mode="silent",shots=None,*,score=False,captions=False,speech=None):
    meta={"id":ref,"title":ref.split("/")[1],"code_file":"render.py","language":"python","kernel_type":"script","is_private":True,"enable_gpu":True,"enable_internet":True,"dataset_sources":[],"competition_sources":[],"kernel_sources":[]}
    (folder/"kernel-metadata.json").write_text(json.dumps(meta),encoding="utf-8")
    script=(ROOT/"tools"/"kaggle_personal_render.py").read_text(encoding="utf-8")
    # JSON is represented as a Python string literal; screenplay cannot become executable code.
    speech=speech or {}
    tracks={str(i):encode_voice(b) for i,b in speech.items() if any(s.get("attachment")==i for s in shots or [])}
    payload=json.dumps({"id":rid,"seconds":seconds,"prompts":prompts,"mode":mode,"shots":shots or [],
                        "assets":bundled_assets(shots or [],score),"speech":tracks,"captions":captions},ensure_ascii=True)
    (folder/"render.py").write_text("import json\nPLAN=json.loads("+repr(payload)+")\n"+script,encoding="utf-8")
def active_job(uid):
    # A lost device receipt or re-login should not permanently block the owner.
    with LOCK:
        for rid,job in JOBS.items():
            if job["status"] not in ("submitting","queued","running","fetching","unknown"):continue
            try:_,seconds=identify(uid,job["receipt"])
            except Error:continue
            return {"receipt":job["receipt"],"mode":receipt_mode(job["receipt"]),
                    "request_id":rid,"seconds":seconds,"created":int(1000*job["time"])}
    return None

def submit(uid,body):
    if not available():raise Error(503,"Personal GPU test not configured.")
    if body.get("personal_consent") is not True:raise Error(400,"Confirm personal, noncommercial testing and transfer to a private Kaggle notebook.")
    seconds=body.get("seconds")
    if type(seconds) is not int:raise Error(400,"Invalid duration.")
    try:rid=uuid.UUID(body.get("request_id","")).hex
    except (ValueError,TypeError,AttributeError):raise Error(400,"Invalid request ID.")
    mode=body.get("mode","silent")
    if mode not in ("silent","dialogue"):raise Error(400,"Invalid rendering mode.")
    plan=body.get("plan")
    choices(plan,seconds)
    speech=attachments(body,plan)
    if speech and mode!="dialogue":raise Error(400,"Use dialogue mode for voice clips.")
    shots=dialogue_shots(plan,seconds,speech) if mode=="dialogue" else silent_shots(plan,seconds)
    prompts=[b["prompt"] for b in shots]
    score=mode=="dialogue" and body.get("score") is True
    captions=mode=="dialogue" and body.get("captions") is True
    if captions and any(not b["line"].isascii() and re.search(r"[\u0900-\u0dff]",b["line"]) for b in shots):
        raise Error(400,"Turn off English subtitles for this script.")
    ref=kernel(uid,rid,mode);r=receipt(uid,rid,seconds,mode)
    with LOCK:
        # Never hold the single-render slot indefinitely for an abandoned browser.
        for job_id,job in list(JOBS.items()):
            if time.time()-job["time"]>86400 and job["status"] not in ("fetching","submitting"):
                JOBS.pop(job_id,None)
        if rid in JOBS:
            if JOBS[rid]["receipt"]!=r:raise Error(409,"Request ID already used for a different duration.")
            if JOBS[rid]["status"] not in ("not_found","rejected"):return {"receipt":r,"status":JOBS[rid]["status"]}
            del JOBS[rid]
        if any(j["status"] in ("submitting","queued","running","fetching","unknown") for j in JOBS.values()):
            raise Error(409,"A personal GPU test is already active. Refresh its status first.")
        JOBS[rid]={"status":"submitting","receipt":r,"time":time.time()}
    def worker():
        try:
            try:state=remote_status(ref)
            except Error as exc:
                # The API sometimes gives 403 for a new, missing slug. Confirm read access
                # with the authenticated account before one push of the owner-scoped random ID.
                if exc.status not in (403,404):raise
                if exc.status==403:account_check()
                with tempfile.TemporaryDirectory(prefix="privi-kernel-") as d:
                    package(pathlib.Path(d),ref,rid,seconds,prompts,mode,shots,score=score,captions=captions,speech=speech)
                    call("push","-p",d,timeout=90)
                state="queued"
            with LOCK:JOBS[rid].update(status=state,submitted=time.time())
        except Error as exc:
            with LOCK:JOBS[rid].update(status="rejected" if exc.status in (400,401,403,404,422,429) else "unknown",message=str(exc))
        except Exception:
            with LOCK:JOBS[rid].update(status="unknown",message="Test submission could not be confirmed.")
    threading.Thread(target=worker,daemon=True).start()
    return {"receipt":r,"status":"submitting"}
def probe(path,seconds,mode="silent"):
    if not path.is_file() or not 0<path.stat().st_size<=LIMIT:raise Error(502,"Missing or oversized MP4.")
    try:
        p=subprocess.run(["ffprobe","-v","error","-show_streams","-show_format","-of","json",str(path)],capture_output=True,text=True,check=True,timeout=12)
        obj=json.loads(p.stdout)
        video=next(s for s in obj["streams"] if s["codec_type"]=="video")
        if abs(float(obj["format"]["duration"])-seconds)>0.25 or video["codec_name"]!="h264" or (video["width"],video["height"])!=(288,512):raise ValueError()
        audio=next((s for s in obj["streams"] if s["codec_type"]=="audio"),None)
        if mode=="dialogue" and (not audio or audio["codec_name"]!="aac" or abs(float(audio["duration"])-seconds)>0.3):raise ValueError()
        if abs(float(video["duration"])-seconds)>0.3 or int(video["nb_frames"])!=seconds*16:raise ValueError()
        if mode=="silent" and audio:raise ValueError()
    except (OSError,ValueError,KeyError,StopIteration,subprocess.SubprocessError):raise Error(502,"Generated MP4 did not pass duration or video-format validation.")
def result_path(rid,mode="silent"):return pathlib.Path(tempfile.gettempdir())/("privi-personal-"+rid+("-d" if mode=="dialogue" else ""))/"movie.mp4"
def fetch_output(uid,rid,seconds,mode="silent"):
    dest=result_path(rid,mode)
    try:
        with tempfile.TemporaryDirectory(prefix="privi-output-") as d:
            call("output",kernel(uid,rid,mode),"-p",d,"--file-pattern",r"^(movie\.mp4|manifest\.json)$",timeout=180)
            root=pathlib.Path(d)
            m=json.loads((root/"manifest.json").read_text())
            expected={"id":rid,"seconds":seconds,"shots":seconds//5,"audio":mode=="dialogue"}
            if mode=="dialogue":
                spoken=m.get("speaking_shots")
                if type(spoken) is not int or not 1<=spoken<=seconds//5 or m.get("lip_sync_engine")!="wav2lip":raise Error(502,"Missing speaking-shot manifest.")
                expected.update(speaking_shots=spoken,lip_sync_engine="wav2lip")
            if m!=expected:raise Error(502,"Result manifest does not match this test.")
            probe(root/"movie.mp4",seconds,mode)
            dest.parent.mkdir(mode=0o700,exist_ok=True)
            # Keep only the latest validated local test; older private results remain on Kaggle.
            for old in dest.parent.parent.glob("privi-personal-*/movie.mp4"):
                if old!=dest and re.fullmatch(r"privi-personal-[0-9a-f]{32}(?:-d)?",old.parent.name):old.unlink(missing_ok=True)
            shutil.copyfile(root/"movie.mp4",dest.with_suffix(".part"))
            os.chmod(dest.with_suffix(".part"),0o600)
            dest.with_suffix(".part").replace(dest)
        with LOCK:JOBS[rid].update(status="completed",message="")
    except Exception as e:
        msg=str(e) if isinstance(e,Error) else "Output was incomplete. Refresh to retrieve it again."
        with LOCK:JOBS[rid].update(status="retrieve_failed",message=msg)
def failure_message(ref):
    # A log may include private dialogue or credentials. Return only predefined explanations.
    try:log=call("logs",ref,timeout=12)[-12000:]
    except Error:log=""
    for pattern,reason in (
        ("out of memory","The GPU ran out of memory. Try a shorter cut or a smaller cast."),
        ("GPU unavailable","No free GPU was allocated to this run."),
        ("No face|face not detected|face missing","A face left the shot. Use one front-facing speaker and keep their mouth visible."),
        ("Dialogue too long","A line was too long. Use shorter phrases in Scenes."),
        ("Dialogue audio invalid","A voice track was silent or invalid. Check the attached clips."),
        ("frame variation|lacks motion","A shot failed the motion check. Add visible action and try a new render."),
        ("No space left","The GPU workspace ran out of disk space."),
        ("ModuleNotFound|CalledProcessError.*pip","The GPU could not install a required package."),
        ("huggingface|snapshot_download|ConnectionError","The GPU could not download a required model."),
        ("quota|time limit","Kaggle reached its GPU or time limit.")):
        if re.search(pattern,log,re.I):return reason
    return "Kaggle stopped the render. Check the account's GPU quota and internet access before starting a new job."

def status(uid,value,retry=False):
    if not available():raise Error(503,"Personal GPU test not configured.")
    rid,seconds=identify(uid,value)
    mode=receipt_mode(value)
    def response(state,message=""):
        return {"status":state,"shots_total":seconds//5,"shots_done":seconds//5 if state=="completed" else None,
                "audio":mode=="dialogue","message":message}
    with LOCK:
        j=JOBS.setdefault(rid,{"status":"unknown","time":time.time(),"receipt":value})
        if j["receipt"]!=value:raise Error(409,"Receipt does not match this GPU job.")
        state=j["status"]
        if state in ("submitting","fetching","rejected") or (state=="retrieve_failed" and not retry):
            return response(state,j.get("message",""))
        if state=="completed" and result_path(rid,mode).is_file():return response(state)
        if state=="failed" and j.get("message"):return response(state,j["message"])
        previous=j.get("message","")
    ref=kernel(uid,rid,mode)
    try:state=remote_status(ref)
    except Error as exc:
        if exc.status not in (403,404):raise
        with LOCK:
            # Briefly missing right after push is not proof the GPU job was lost.
            if time.time()-j.get("submitted",j["time"])<60 and j["status"]!="unknown":
                return response("queued","Waiting for Kaggle to publish the job status.")
            j["status"]="not_found"
        return response("not_found",previous or str(exc))
    message=failure_message(ref) if state=="failed" else ""
    with LOCK:
        if j["status"]=="fetching":state="fetching"
        elif state=="output_ready":
            j["status"]="fetching";state="fetching"
            threading.Thread(target=fetch_output,args=(uid,rid,seconds,mode),daemon=True).start()
        else:j.update(status=state,message=message)
    return response(state,message)
def media(uid,value):
    if not available():raise Error(503,"Personal GPU test not configured.")
    rid,seconds=identify(uid,value)
    path=result_path(rid,receipt_mode(value))
    if not path.is_file():raise Error(409,"Refresh the test status to retrieve the result.")
    # The cached file was validated before atomic publication; avoid repeating ffprobe for each range request.
    if not 0<path.stat().st_size<=LIMIT:raise Error(502,"Invalid cached media size.")
    return path
