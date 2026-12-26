"""Windows profiles, one server per run. python bench.py dflash mtp dmtp"""
from pathlib import Path
import argparse
import base64
import json
import re
import runpy
import subprocess as sp
import tempfile
import time

import psutil
import requests

here = Path(__file__).resolve().parent
inputs = here.parent / "18-basalt-vision-multimodal" / "inputs"
legacy = runpy.run_path(str(here.parent / "16-basalt-lora-prefix-cache-8gb" / "bench.py"))
cli = argparse.ArgumentParser()
cli.add_argument("names", nargs="+")
cli.add_argument("--engine", type=Path, default=Path("G:/Basalt/basalt-55b688b-windows-x64"))
cli.add_argument("--weights", type=Path, default=Path("G:/models/Qwen4-35B-A3B-Basalt"))
cli.add_argument("--port", type=int, default=18510)
cli.add_argument("--out", type=Path, default=here.parents[1] / "data")
args = cli.parse_args()
s = requests.Session()
s.trust_env = False
base = "qwen4-local"
opened = "qwen4-open"

def settings(name, port):
    parts = name.split("-")
    drafter = {"dflash":"dflash2", "mtp":"mtp", "dmtp":"dmtp"}[parts[0]]
    short = "128" in parts
    model = {
        "alias":base, "model":str(args.weights / "Qwen4-35B-A3B-NVFP4.basalt"),
        "max-running":1, "max-context":131072 if short else 262144,
        "kv":"int8" if "int8" in parts else "nvfp4", "kv-resident":20480,
        "ple-io":"direct" if "direct" in parts else "ram", "pool-workers":4,
        "ram-reserve-mib":3072, "drafter":drafter,
        "spec":4 if drafter=="mtp" and "s8" not in parts else 8,
        "prompt-cache":1 if short else 6,
        "vision":"off" if "off" in parts else "dynamic",
    }
    if "new" in parts:
        model["model"]=str(args.weights / "Qwen4-35B-A3B-NVFP4-DMTP.basalt")
    if "park" in parts:
        model["conversation-cache-mib"]=1024
    models = [model]
    if "plain" not in parts:
        models.append({"alias":opened,"base":base,
                       "adapter":str(args.weights / "adapters/OpenUncensored/adapter_model.safetensors")})
    return {"version":2,"server":{"host":"127.0.0.1","port":port},"models":models}

def user(content):
    return {"role":"user","content":content}

def image(filename, question):
    data = base64.b64encode((inputs / (filename+".png")).read_bytes()).decode()
    return user([{"type":"image_url","image_url":{"url":"data:image/png;base64,"+data}},
                 {"type":"text","text":question}])

def memory():
    gpu = sp.check_output(["nvidia-smi","--query-gpu=memory.free","--format=csv,noheader,nounits"],text=True)
    return dict(vram_free_mib=int(gpu.splitlines()[0]),ram_free_mib=round(psutil.virtual_memory().available/2**20))

def run(name,port,folder):
    url = f"http://127.0.0.1:{port}"
    cfg = settings(name,port)
    path = folder / (name+".json")
    path.write_text(json.dumps(cfg),encoding="utf8")
    log = folder / (name+".log")
    dest = args.out / f"bench-daily-{name}.json"
    report = dict(profile=name,config=cfg,before=memory(),runs=[])
    if dest.exists():
        raise FileExistsError(dest)
    def save():
        dest.write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n",encoding="utf8")
    def lines():
        return log.read_text(encoding="utf8",errors="replace").splitlines()
    def ask(tag,model,msgs,expected=None,limit=256):
        body=dict(model=model,messages=msgs,temperature=0,enable_thinking=False,stream=True,
                  stream_options={"include_usage":True},max_tokens=limit)
        text=""
        row=dict(case=tag,model=model)
        offset=len(lines())
        start=time.perf_counter()
        with s.post(url+"/v1/chat/completions",json=body,stream=True,timeout=240) as res:
            if res.status_code!=200:
                raise RuntimeError(res.text[:350])
            for raw in res.iter_lines(chunk_size=1):
                if not raw.startswith(b"data: ") or raw.endswith(b"[DONE]"):
                    continue
                event=json.loads(raw[6:])
                if event.get("error"):
                    raise RuntimeError(event["error"])
                if event.get("usage"):
                    row["usage"]=event["usage"]
                for choice in event.get("choices",[]):
                    token=choice.get("delta",{}).get("content")
                    if token:
                        row.setdefault("ttft",round(time.perf_counter()-start,3))
                        text+=token
        row.update(wall=round(time.perf_counter()-start,3),answer=text)
        if expected is not None:
            row.update(expected=expected,correct=text.strip()==expected)
        for _ in range(25):
            stats=[x for x in lines()[offset:] if "s1 done" in x or "image_tokens=" in x]
            if any("s1 done" in x for x in stats):
                break
            time.sleep(.04)
        row["log"]=stats
        match=re.search(r"tg=\d+ ([\d.]+)t/s"," ".join(stats))
        if match:
            row["decode"]=float(match[1])
        report["runs"].append(row)
        save()
        print(name,tag,model,row.get("ttft"),row["wall"],row.get("decode"),row.get("correct",""),flush=True)
        if not text:
            raise RuntimeError("empty response")
        return {"role":"assistant","content":text}

    try:
        s.get(url+"/health",timeout=1)
    except requests.ConnectionError:
        pass
    else:
        raise RuntimeError(f"Busy port {port}")
    start=time.monotonic()
    with log.open("wb") as stream:
        proc=sp.Popen([args.engine/"bin/basalt.exe","serve","--config",path],
                      cwd=args.engine,stdout=stream,stderr=sp.STDOUT,creationflags=sp.CREATE_NO_WINDOW)
        try:
            while time.monotonic()-start<180:
                if proc.poll() is not None:
                    raise RuntimeError("startup failed")
                try:
                    health=s.get(url+"/health",timeout=3).json()
                    if health.get("loaded"):
                        break
                except requests.RequestException:
                    pass
                time.sleep(.5)
            else:
                raise RuntimeError("startup timed out")
            report.update(ready_s=round(time.monotonic()-start,2),loaded=memory(),
                          startup=[x for x in lines() if re.search(r"floor |loaded +\d|ctx=|warning:|adapter  ",x)])
            print(name,report["ready_s"],report["loaded"],flush=True)
            selected=opened if len(cfg["models"])>1 else base
            ask("warmup",base,[user("Ответь только словом ГОТОВ.")],limit=16)
            for model in dict.fromkeys([selected,base]):
                ask("go",model,[user(legacy["PROMPT_GO"])])
                ask("ru",model,[user(legacy["PROMPT_RU"])])
                if health["images"]:
                    fname,expected=("ui0","LK-482") if model==opened else ("ui1","AN-294")
                    ask("png",model,[image(fname,"Укажи номер сборки со статусом Ошибка. В ответе только номер.")],expected,32)
            histories={}
            for model in dict.fromkeys([selected,base]):
                history=[]
                for i in range(1,4):
                    history.append(user(legacy[f"TURN{i}_Q"]))
                    history.append(ask(f"long{i}",model,history))
                histories[model]=history
            if selected!=base:
                for model in [selected,base]:
                    history=histories[model]+[user("Сколько было строк в исходном логе? Только число.")]
                    ask("return",model,history,limit=32)
            if "deep" in name.split("-"):
                context="\n".join(f"Раздел {j}\n"+legacy["CONTEXT_32K"] for j in range(3))
                history=[user(context+"\nОтветь одним словом ГОТОВ.")]
                history.append(ask("deep",selected,history,limit=16))
                history.append(image("bars1","Значения столбцов A,B,C,D по порядку? Только четыре целых числа через запятую без пробелов."))
                history.append(ask("deep-png",selected,history,"60,20,80,40",32))
                history.append(user("Напиши парсер строки этого лога на Go с обработкой ошибок."))
                ask("deep-code",selected,history)
            if "stretch" in name.split("-"):
                markers={0:"VX427",3:"NZ821",6:"BK319"}
                blocks=[]
                for j in range(7):
                    header=f"Группа {j}."
                    if j in markers:
                        header+=f" Контрольная метка: {markers[j]}."
                    blocks.append(header+"\n"+legacy["CONTEXT_32K"])
                history=[user("\n".join(blocks)+"\nНазови контрольные метки групп 0, 3 и 6. Ответь только тремя кодами через запятые без пробелов.")]
                history.append(ask("stretch",selected,history,",".join(markers.values()),48))
                history.append(image("bars0","Значения столбцов A,B,C,D по порядку? Только четыре целых числа через запятую без пробелов."))
                history.append(ask("stretch-png",selected,history,"40,80,20,60",32))
                history.append(user(legacy["TURN2_Q"]))
                ask("stretch-code",selected,history)
            report["end"]=memory()
            save()
        except Exception as exc:
            report.update(error=str(exc),tail=lines()[-8:])
            save()
            print(name,exc,report["tail"],flush=True)
        finally:
            if proc.poll() is None:
                sp.run(["taskkill.exe","/PID",str(proc.pid),"/T","/F"],stdout=sp.DEVNULL,check=True)
            time.sleep(4)

with tempfile.TemporaryDirectory(prefix="qwen19-") as work:
    for index,name in enumerate(args.names):
        run(name,args.port+index,Path(work))
