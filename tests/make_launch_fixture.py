"""Generate synthetic test-only reference images; never publish as generated movies."""
import base64,io,json,pathlib
from PIL import Image
actors=[{"name":"Arjun","age":"adult","clothes":"black jacket"},{"name":"Meera","age":"adult","clothes":"blue coat"}]
scenes=[{"text":"Arjun walks through the station.","speaker":"Arjun","voiceLine":"Hello.","background":"Old railway station","durationSeconds":5},{"text":"Meera looks towards the tracks.","speaker":"Meera","voiceLine":"The train is here.","background":"Old railway station","durationSeconds":5}]
refs=[]
for actor,color in zip(actors,["red","blue"]):
    b=io.BytesIO();Image.new("RGB",(64,64),color).save(b,format="PNG")
    refs.append({"character":actor["name"],"image":"data:image/png;base64,"+base64.b64encode(b.getvalue()).decode()})
plan={"version":2,"title":"Contract fixture","story":"Arjun and Meera at the station.","genre":"Mystery","visualStyle":"Realistic cinematic","characters":actors,"scenes":scenes}
pathlib.Path("privi-realistic-test-package.json").write_text(json.dumps({"format":"privi-realistic-package-v1","plan":plan,"references":refs}))
