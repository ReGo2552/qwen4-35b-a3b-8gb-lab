"""Create deterministic chart and UI test inputs with Pillow on Windows."""
from PIL import Image, ImageDraw, ImageFont
from pathlib import Path

root = Path(__file__).parent / "inputs"
root.mkdir(exist_ok=True)
for variant in range(2):
    im = Image.new("RGB", (960, 540), "#f5f7fb")
    draw = ImageDraw.Draw(im)
    def label(x,y,s,size=26):
        draw.text((x,y),s,font=ImageFont.truetype("arial.ttf",size),fill="#102038")
    label(45,28,"Заявки по отделам",34)
    for n in range(0,101,20):
        y = 455 - 3.4*n
        draw.line((100,y,900,y),fill="#cad3e2",width=2)
        label(40,y-12,str(n),20)
    for i,n in enumerate(([40,80,20,60],[60,20,80,40])[variant]):
        x = 145 + i*200
        draw.rectangle((x,455-3.4*n,x+108,455),fill="#356bc2")
        label(x+44,474,"ABCD"[i])
    im.save(root/f"bars{variant}.png")
    im = Image.new("RGB",(1200,680),"white")
    draw = ImageDraw.Draw(im)
    label(46,45,"Журнал сборок",38)
    for i,s in enumerate(["Сервис","Сборка","Состояние","Время"]):
        label(50+i*290,150,s)
    for i,service in enumerate(["api","worker","web","auth"]):
        y = 232+i*103
        draw.line((50,y-22,1140,y-22),fill="#cad3e2")
        fail = i == (1,3)[variant]
        draw.ellipse((597,y+6,613,y+22),fill="crimson" if fail else "green")
        for j,s in enumerate([service,["XR-709","LK-482","VP-631","AN-294"][i],"Ошибка" if fail else "Готово",f"14:{12+3*i}"]):
            label(50+j*290,y,s)
    im.save(root/f"ui{variant}.png")
    im = Image.new("RGB",(960,540),"white")
    draw = ImageDraw.Draw(im)
    label(45,25,"Время ответа, мс",30)
    for x in range(5):
        label(105+175*x,470,str(2021+x))
    draw.line((125,440,125,110),fill="#8994a1",width=2)
    draw.line((125,440,875,440),fill="#8994a1",width=2)
    if variant:
        draw.line([(135+175*i,y) for i,y in enumerate([320,180,270,120,380])],fill="#356bc2",width=6)
    im.save(root/f"line{variant}.png")

# Reproduce the placement issue from test 11 on synthetic series.
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
for i,anchor in enumerate([1.01,1.20]):
    fig,ax=plt.subplots(figsize=(10,4.5),dpi=140)
    years=list(range(2015,2025))
    ax.stackplot(years,[30,33,40,47,45,36,35,28,37,42],
                 [42,40,32,28,27,23,32,39,30,35],
                 labels=["Механические","Аварии / ошибки пилотов"],alpha=.8)
    ax.set_ylim(0,100)
    ax.set_ylabel("Доля причин сходов, %")
    ax.set_title("Надёжность болидов • учебные данные")
    right=ax.twinx()
    right.plot(years,[28,25,24,29,30,18,14,24,12,16],color="black",label="Доля DNF среди стартовавших, %")
    right.set_ylabel("DNF-рейт, %")
    right.set_ylim(0,70)
    h,l=ax.get_legend_handles_labels()
    a,b=right.get_legend_handles_labels()
    ax.legend(h+a,l+b,loc="center left",bbox_to_anchor=(anchor,.5),frameon=False)
    fig.tight_layout()
    fig.savefig(root/f"legend{i}.png")
    plt.close(fig)
