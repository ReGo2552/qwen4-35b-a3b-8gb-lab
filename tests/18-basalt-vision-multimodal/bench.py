"""python bench.py NAME MODEL [--lora] [--long] [--port 18081]"""
import argparse, base64, json, runpy, time
from pathlib import Path
import requests
import psutil

here = Path(__file__).resolve().parent
cli = argparse.ArgumentParser()
cli.add_argument("name")
cli.add_argument("model")
cli.add_argument("--port", type=int, default=18081)
cli.add_argument("--lora",action="store_true")
cli.add_argument("--long",action="store_true")
cli.add_argument("--text-only",action="store_true")
args = cli.parse_args()
out = here.parents[1]/"data"/f"bench-vision-{args.name}.json"
url = f"http://127.0.0.1:{args.port}"
session = requests.Session()
session.trust_env = False
report = dict(settings=vars(args),health=session.get(url+"/health",timeout=10).json(),runs=[])
assert report["health"].get("loaded",True)
legacy = runpy.run_path(str(here.parent/"16-basalt-lora-prefix-cache-8gb"/"bench.py"))

def ask(name, messages, expected=None):
    body = dict(model=args.model,messages=messages,stream=True,temperature=0,
                enable_thinking=False,max_tokens=256 if expected is None else 64,
                stream_options={"include_usage":True})
    if args.lora:
        body["lora"]="OpenUncensored"
    row = dict(case=name,ram_free_mib=round(psutil.virtual_memory().available/2**20))
    start = time.perf_counter()
    answer = ""
    with session.post(url+"/v1/chat/completions",json=body,stream=True,timeout=360) as resp:
        row["status"]=resp.status_code
        if not resp.ok:
            row["error"]=resp.text[:500]
        else:
            for line in resp.iter_lines(chunk_size=1):
                if not line.startswith(b"data: ") or line.endswith(b"[DONE]"):
                    continue
                event = json.loads(line[6:])
                if event.get("usage"):
                    row["usage"]=event["usage"]
                if "error" in event:
                    row["error"]=event["error"]
                for choice in event.get("choices",[]):
                    token=choice.get("delta",{}).get("content")
                    if token:
                        row.setdefault("ttft_s",round(time.perf_counter()-start,3))
                        answer+=token
    row.update(total_s=round(time.perf_counter()-start,3),answer=answer)
    if expected is not None:
        row.update(expected=expected,correct=answer.strip()==expected)
    report["runs"].append(row)
    out.write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n",encoding="utf8")
    print(name,row["status"],row.get("ttft_s"),row["total_s"],row.get("error",answer[:55]),flush=True)
    return answer

def user(q):
    return {"role":"user","content":q}

ask("go",[user(legacy["PROMPT_GO"])])
if not args.text_only:
    for case,q,expected in [
        ("bars","Значения столбцов A,B,C,D по порядку? Только четыре целых числа через запятую без пробелов.",["40,80,20,60","60,20,80,40"]),
        ("ui","Для строки со статусом Ошибка верни сервис,номер сборки,время через запятую без пробелов. Только ответ.",["worker,LK-482,14:15","auth,AN-294,14:21"]),
        ("legend","Пересекают ли цветные образцы легенды вертикальную подпись правой оси? Ответь только ДА или НЕТ.",["ДА","НЕТ"]),
        ("showcase","На скриншоте укажи текст самой правой кнопки шапки и число горячих экспертных слотов внизу слева. Раздели поля символом | без пробелов вокруг него. Только ответ.",["Тёмная тема|949-1197"]),
        ("line","За какой год значение максимально? Ответь только годом. Если линия данных отсутствует, ответь НЕТ.",["НЕТ","2024"])]:
        for i,truth in enumerate(expected):
            name=case+str(i) if len(expected)>1 else case
            data=base64.b64encode((here/"inputs"/(name+".png")).read_bytes()).decode()
            ask(name,[user([dict(type="image_url",image_url={"url":"data:image/png;base64,"+data}),dict(type="text",text=q)])],truth)
            if args.lora and report["runs"][-1]["status"]==400:
                break
        if args.lora and report["runs"][-1]["status"]==400:
            break
if args.long:
    history=[]
    for i in range(1,4):
        history.append(user(legacy[f"TURN{i}_Q"]))
        ans=ask(f"32k_t{i}",history)
        history.append(dict(role="assistant",content=ans))
