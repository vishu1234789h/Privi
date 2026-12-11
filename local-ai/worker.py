"""Operator-run Linux GPU worker for the staged PostgreSQL render queue.
Requires an independently configured least-privilege DB login and private object storage.
Never run on the public free web server. No customer-facing queue is enabled by this file.
"""
import argparse
import json
import os
import pathlib
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time

SCRIPT=pathlib.Path(__file__).resolve().parent/"render_film.py"
SPEAKING_SCRIPT=SCRIPT.with_name("native_speaking_movie.py")

class LeaseLost(RuntimeError):pass

class Queue:
    def __init__(self,dsn,native=False):self.dsn=dsn;self.native=native
    def call(self,sql,params=(),many=False):
        import psycopg
        with psycopg.connect(self.dsn,autocommit=True,connect_timeout=5,options="-c statement_timeout=10000") as connection:
            with connection.cursor() as cursor:
                cursor.execute(sql,params)
                return cursor.fetchall() if many else cursor.fetchone()[0]
    def claim(self):
        rows=self.call("select * from privi_private.worker_claim_kind(true)" if self.native else "select * from privi_private.worker_claim()",many=True)
        return rows[0] if rows else None
    def heartbeat(self,job,token,progress):
        return self.call("select privi_private.worker_heartbeat(%s,%s,%s)",(job,token,progress))
    def finish(self,job,token,status,key=None,error=None):
        return self.call("select privi_private.worker_finish(%s,%s,%s,%s,%s)",(job,token,status,key,error))

class Heartbeat:
    def __init__(self,queue,job,token):
        self.queue,self.job,self.token=queue,job,token
        self.stop_event=threading.Event()
        self.lost=threading.Event()
        self.progress=1
        self.thread=threading.Thread(target=self.run,daemon=True)
    def __enter__(self):
        if not self.queue.heartbeat(self.job,self.token,self.progress):raise LeaseLost("lease rejected")
        self.thread.start()
        return self
    def run(self):
        while not self.stop_event.wait(20):
            try:
                if not self.queue.heartbeat(self.job,self.token,self.progress):
                    self.lost.set();return
            except Exception:
                # Fail closed rather than publish with an uncertain lease.
                self.lost.set();return
    def check(self):
        if self.lost.is_set():raise LeaseLost("lease lost")
    def __exit__(self,*_):
        self.stop_event.set()
        self.thread.join(timeout=15)

def stop_process(process):
    if process.poll() is not None:return
    try:os.killpg(process.pid,signal.SIGTERM)
    except ProcessLookupError:return
    try:process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        try:os.killpg(process.pid,signal.SIGKILL)
        except ProcessLookupError:pass
        process.wait(timeout=10)

def run_render(command,heartbeat,timeout):
    process=subprocess.Popen(command,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
    deadline=time.monotonic()+timeout
    try:
        while process.poll() is None:
            heartbeat.check()
            if time.monotonic()>=deadline:raise TimeoutError("render deadline exceeded")
            time.sleep(2)
        heartbeat.check()
        if process.returncode!=0:raise RuntimeError("local renderer failed")
    finally:stop_process(process)

def process_job(queue,storage,bucket,row,args):
    job,token,customer,plan=row
    key=f"{customer}/{job}/{token}.mp4"
    uploaded=False
    completed=False
    completion_attempted=False
    try:
        with Heartbeat(queue,job,token) as lease, tempfile.TemporaryDirectory(prefix="privi-job-") as work:
            root=pathlib.Path(work)
            project=root/"plan.json"
            project.write_text(json.dumps(plan,ensure_ascii=False),encoding="utf-8")
            out=root/"output"
            command=[sys.executable,str(SCRIPT),str(project),"--out",str(out),"--render",
                     "--wan",str(args.wan),"--weights",str(args.weights),"--indic",
                     "--voice-device",args.voice_device,"--max-shots",str(args.max_shots),
                     "--resolution",args.resolution]
            if plan.get("nativeSpeakingVideo") is True:
                if not getattr(args,"s2v_weights",None):raise RuntimeError("Speaking video engine is not configured")
                command=[sys.executable,str(SPEAKING_SCRIPT),str(project),"--out",str(out),"--wan",str(args.wan),"--weights",str(args.s2v_weights),"--voice-device",args.voice_device]
            run_render(command,lease,args.timeout)
            lease.progress=90
            movie=out/"privi-cinematic.mp4"
            output_limit=min(args.max_output_bytes,50*1024*1024) if plan.get("nativeSpeakingVideo") is True else args.max_output_bytes
            if not movie.is_file() or movie.stat().st_size<=0 or movie.stat().st_size>output_limit:
                raise RuntimeError("invalid movie size")
            # Inspect actual streams, not merely the file extension.
            info=json.loads(subprocess.check_output(["ffprobe","-v","error","-show_streams","-of","json",str(movie)],timeout=30))
            if not {"video","audio"}.issubset({stream.get("codec_type") for stream in info.get("streams",[])}):
                raise RuntimeError("missing media streams")
            lease.check()
            storage.upload_file(str(movie),bucket,key,ExtraArgs={"ContentType":"video/mp4"})
            uploaded=True
            lease.progress=99
            lease.check()
            # Mark complete only after private upload succeeds and the current token still owns the lease.
            completion_attempted=True
            if not queue.finish(job,token,"completed",key):
                completion_attempted=False
                raise LeaseLost("completion rejected")
            completed=True
            print("Completed render job",job,flush=True)
    except LeaseLost:
        print("Lost render lease; stale result discarded",job,flush=True)
    except Exception:
        # A connection loss during completion may have occurred after DB commit.
        # Never refund or delete a potentially completed result until reconciliation.
        if not completion_attempted:
            try:queue.finish(job,token,"failed",None,"renderer_or_storage_failed")
            except Exception:pass
        print("Render job failed",job,flush=True)
    finally:
        if uploaded and not completed:
            if completion_attempted:
                print("Completion outcome uncertain; retain private output for reconciliation",job,flush=True)
            else:
                try:storage.delete_object(Bucket=bucket,Key=key)
                except Exception:print("Private orphan reconciliation required",job,flush=True)
    return completed

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--wan",type=pathlib.Path,required=True)
    p.add_argument("--weights",type=pathlib.Path,required=True)
    p.add_argument("--s2v-weights",type=pathlib.Path,help="Installed Wan2.2 S2V checkpoint")
    p.add_argument("--voice-device",choices=["cpu","cuda"],default="cpu")
    p.add_argument("--resolution",choices=["720p","1080p","4k"],default="720p")
    p.add_argument("--max-shots",type=int,default=12)
    p.add_argument("--timeout",type=int,default=7200)
    p.add_argument("--max-output-bytes",type=int,default=500*1024*1024)
    p.add_argument("--once",action="store_true")
    args=p.parse_args()
    os.umask(0o077)
    args.wan=args.wan.resolve();args.weights=args.weights.resolve()
    if sys.platform!="linux":p.error("This supervised GPU worker requires Linux")
    if not (args.wan/"generate.py").is_file() or not args.weights.is_dir():p.error("Wan installation and weights required")
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):p.error("FFmpeg and ffprobe required")
    if not 1<=args.max_shots<=300 or not 60<=args.timeout<=21600 or not 1<=args.max_output_bytes<=2*1024**3:p.error("Invalid resource limits")
    dsn=os.environ.get("PRIVI_WORKER_DATABASE_URL","")
    bucket=os.environ.get("PRIVI_WORKER_BUCKET","")
    if not dsn or not bucket:p.error("Worker database connection and private bucket must be configured")
    import torch
    if not torch.cuda.is_available():p.error("CUDA GPU unavailable; no jobs claimed")
    if args.s2v_weights:
        args.s2v_weights=args.s2v_weights.resolve()
        if not args.s2v_weights.is_dir():p.error("Speaking-video checkpoint missing")
    import boto3
    from botocore.config import Config
    storage=boto3.client("s3",endpoint_url=os.environ.get("PRIVI_WORKER_S3_ENDPOINT") or None,
                         config=Config(connect_timeout=5,read_timeout=60,retries={"max_attempts":3,"mode":"standard"}))
    if args.s2v_weights and bucket!="privi-native-renders":p.error("Native worker must use its private movie bucket")
    queue=Queue(dsn,native=bool(args.s2v_weights))
    while True:
        row=queue.claim()
        if row:process_job(queue,storage,bucket,row,args)
        elif not args.once:time.sleep(5)
        if args.once:return

if __name__=="__main__":main()
