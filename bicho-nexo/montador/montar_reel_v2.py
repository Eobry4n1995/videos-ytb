"""Montador v2 do Bicho Nexo (grátis: Pillow + ffmpeg).

Novidades: clipes de vídeo + fotos, narração frase por frase com tempos por palavra (Whisper),
legenda em blocos de 2-3 palavras com a palavra falada em destaque, posição da legenda por cena,
trilha com ducking, whoosh nos cortes e "pop" nas palavras-chave.

Uso: python montar_reel_v2.py projeto.json [--previa]
"""
import json, re, subprocess, sys, unicodedata, wave
from pathlib import Path
from PIL import Image

W, H, FPS = 1080, 1920, 30
PAUSA = 0.18  # silêncio entre frases


def sa(s):
    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn")


def limpo(s):
    return re.sub(r"[^\w]", "", sa(s))


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(r.stderr[-2000:])
    return r


def dur(a):
    return float(run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(a)]).stdout)


# ------------------------------------------------------------------ narração
def montar_voz(cfg, base, tmp):
    """Concatena as frases cortando silêncio das pontas; devolve palavras com tempo global."""
    palavras, partes, t = [], [], 0.25
    for i, fr in enumerate(cfg["frases"]):
        pal = json.loads((base / fr["palavras"]).read_text(encoding="utf-8"))
        texto = fr["texto"].split()
        d = dur(base / fr["audio"])
        a = max(0.0, pal[0]["inicio"] - 0.06) if pal else 0.0
        b = min(d, pal[-1]["fim"] + 0.12) if pal else d
        seg = tmp / f"f{i:02d}.wav"
        run(["ffmpeg", "-y", "-ss", f"{a:.3f}", "-to", f"{b:.3f}", "-i", str(base / fr["audio"]),
             "-ac", "1", "-ar", "44100", "-af", "afade=t=in:d=0.02,areverse,afade=t=in:d=0.04,areverse", str(seg)])
        # usa o texto do roteiro (grafia certa) com os tempos do Whisper
        tempos = [(p["inicio"] - a + t, p["fim"] - a + t) for p in pal]
        if len(tempos) != len(texto):  # reparte proporcional se o Whisper juntou/partiu palavras
            ini, fim = (tempos[0][0], tempos[-1][1]) if tempos else (t, t + b - a)
            pesos = [len(w) + 1.5 for w in texto]; s = sum(pesos); acc = 0
            tempos = []
            for w in pesos:
                tempos.append((ini + (fim - ini) * acc / s, ini + (fim - ini) * (acc + w) / s)); acc += w
        for w, (i0, i1) in zip(texto, tempos):
            palavras.append({"texto": w, "inicio": i0, "fim": i1, "frase": i})
        partes.append((seg, t))
        t += (b - a) + fr.get("pausa", PAUSA)
    total = t + cfg.get("cauda", 0.6)
    voz = tmp / "voz.wav"
    entradas, filtros = [], []
    for k, (seg, t0) in enumerate(partes):
        entradas += ["-i", str(seg)]
        filtros.append(f"[{k}]adelay={int(t0 * 1000)}|{int(t0 * 1000)}[d{k}]")
    filtros.append("".join(f"[d{k}]" for k in range(len(partes))) + f"amix=inputs={len(partes)}:normalize=0,apad,atrim=0:{total:.3f}[v]")
    run(["ffmpeg", "-y", *entradas, "-filter_complex", ";".join(filtros), "-map", "[v]", "-ar", "44100", str(voz)])
    return voz, palavras, total


# ------------------------------------------------------------------ cenas
def achar(palavras, frase, depois=0):
    alvo = [limpo(x) for x in frase.split()]
    for i in range(depois, len(palavras)):
        if [limpo(p["texto"]) for p in palavras[i:i + len(alvo)]] == alvo:
            return i
    raise ValueError(f"não achei '{frase}' no roteiro")


def cortes_das_cenas(cenas, palavras, total):
    ini, ultimo = [], 0
    for k, c in enumerate(cenas):
        if k == 0:
            ini.append(0.0); continue
        if "t" in c:
            ini.append(float(c["t"])); continue
        i = achar(palavras, c["a_partir_de"], ultimo); ultimo = i
        ini.append(max(ini[-1] + 0.5, palavras[i]["inicio"] - 0.08))
    return list(zip(ini, ini[1:] + [total]))


class Fonte:
    """Entrega quadros 'cover' (maiores que a tela, para o zoom) de foto ou clipe."""

    def __init__(self, base, c, n, folga):
        self.SW, self.SH = int(W * folga) // 2 * 2, int(H * folga) // 2 * 2
        p = base / c["midia"]
        self.foco = c.get("foco_x", 0.5); self.focoy = c.get("foco_y", 0.5)
        if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"):
            self.img = self.cobrir(Image.open(p).convert("RGB")); self.proc = None
        else:
            self.img = None
            vel = c.get("velocidade", 1.0)
            # recorta para 9:16 já no ffmpeg com foco horizontal
            vf = (f"setpts=PTS/{vel},fps={FPS},scale={self.SW}:{self.SH}:force_original_aspect_ratio=increase,"
                  f"crop={self.SW}:{self.SH}:(iw-{self.SW})*{self.foco}:(ih-{self.SH})*{self.focoy}")
            if c.get("espelhar"):
                vf += ",hflip"
            if c.get("filtro"):  # ex.: "eq=brightness=0.06:contrast=1.1"
                vf += "," + c["filtro"]
            self.proc = subprocess.Popen(["ffmpeg", "-v", "error", "-ss", str(c.get("inicio_midia", 0)), "-i", str(p),
                                          "-vf", vf, "-frames:v", str(n), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                                         stdout=subprocess.PIPE)
            self.ultimo = None

    def cobrir(self, img):
        s = max(self.SW / img.width, self.SH / img.height)
        img = img.resize((max(self.SW, round(img.width * s)), max(self.SH, round(img.height * s))), Image.LANCZOS)
        x = int((img.width - self.SW) * self.foco); y = int((img.height - self.SH) * self.focoy)
        return img.crop((x, y, x + self.SW, y + self.SH))

    def quadro(self):
        if self.img is not None:
            return self.img
        dados = self.proc.stdout.read(self.SW * self.SH * 3)
        if len(dados) == self.SW * self.SH * 3:
            self.ultimo = Image.frombytes("RGB", (self.SW, self.SH), dados)
        return self.ultimo  # se o clipe acabar, congela o último quadro


# ------------------------------------------------------------------ legenda (ASS)
def t_ass(t):
    cs = int(round(max(0, t) * 100)); h, cs = divmod(cs, 360000); m, cs = divmod(cs, 6000); s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def blocos(palavras, maximo=3):
    out, atual = [], []
    for i, p in enumerate(palavras):
        atual.append(i)
        fim_frase = p["texto"][-1] in ".!?:;," or (i + 1 < len(palavras) and palavras[i + 1]["frase"] != p["frase"])
        curta = len(p["texto"]) <= 2 and i + 1 < len(palavras) and not fim_frase  # não termina bloco em "e", "o", "de"
        if (len(atual) >= maximo and not curta) or fim_frase:
            out.append(atual); atual = []
    if atual:
        out.append(atual)
    return out


def gerar_ass(cfg, palavras, cenas, cortes, total):
    dest = {limpo(w) for d in cfg.get("destaques", []) for w in d.split()}
    fonte = cfg.get("fonte_legenda", "Anton")
    AM, BR, PR = "&H00D7FF&", "&HFFFFFF&", "&H000000&"
    cab = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Leg,{fonte},112,&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,0,0,0,0,100,100,1,0,1,8,5,5,70,70,0,1
Style: Tit,{fonte},60,&H00000000,&H00FFFFFF,&H0000D7FF,&H00000000,0,0,0,0,100,100,1,0,3,14,0,7,56,56,150,1
Style: Cred,Arial,24,&H40FFFFFF,&H00FFFFFF,&H00000000,&H80000000,0,0,0,0,100,100,0,0,1,2,1,9,40,40,60,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    ev = []

    def cena_em(t):
        for k, (a, b) in enumerate(cortes):
            if a <= t < b:
                return cenas[k]
        return cenas[-1]

    for bl in blocos(palavras, cfg.get("palavras_por_bloco", 3)):
        y = {"alto": 520, "meio": 960, "baixo": 1330}[cena_em(palavras[bl[0]]["inicio"]).get("legenda", "baixo")]
        for j, i in enumerate(bl):
            a = palavras[i]["inicio"]
            prox = bl[j + 1] if j + 1 < len(bl) else None
            b = palavras[prox]["inicio"] if prox is not None else min(palavras[i]["fim"] + 0.35,
                                                                     palavras[i + 1]["inicio"] if i + 1 < len(palavras) else total)
            partes = []
            for k in bl:
                w = palavras[k]["texto"].upper().strip(",.:;")
                w = w.replace("{", "").replace("}", "")
                cor = AM if limpo(palavras[k]["texto"]) in dest else BR
                if k == i:
                    pop = r"\t(0,70,\fscx112\fscy112)\t(70,140,\fscx106\fscy106)" if j == 0 else ""
                    partes.append(rf"{{\c{cor}\fscx106\fscy106{pop}}}{w}")
                elif k < i:
                    partes.append(rf"{{\c{cor}\fscx100\fscy100}}{w}")
                else:
                    partes.append(rf"{{\c{cor}\alpha&HFF&\fscx100\fscy100}}{w}{{\alpha&H00&}}")
            ev.append(f"Dialogue: 1,{t_ass(a)},{t_ass(b)},Leg,,0,0,0,,{{\\pos(540,{y})}}" + " ".join(partes))
    for c, (a, b) in zip(cenas, cortes):
        if c.get("titulo"):
            ev.append(f"Dialogue: 2,{t_ass(a + 0.05)},{t_ass(b)},Tit,,0,0,0,,{{\\fad(120,0)}}{c['titulo']}")
        if c.get("credito"):
            ev.append(f"Dialogue: 0,{t_ass(a)},{t_ass(b)},Cred,,0,0,0,,{c['credito']}")
    return cab + "\n".join(ev) + "\n"


# ------------------------------------------------------------------ áudio final
def mixar(cfg, base, voz, palavras, cortes, total, saida_audio):
    ent = ["-i", str(voz)]
    filt = []
    k = 1
    if cfg.get("trilha"):
        ent += ["-stream_loop", "-1", "-i", str(base / cfg["trilha"])]
        vol = cfg.get("trilha_volume", 0.22)
        filt.append(f"[{k}]atrim=0:{total:.3f},volume={vol},afade=t=out:st={total - 1.5:.3f}:d=1.5[m0]")
        filt.append("[0]asplit=2[vz][sc]")
        filt.append("[m0][sc]sidechaincompress=threshold=0.03:ratio=6:attack=20:release=350[m]")
        k += 1
        mix = ["[vz]", "[m]"]
    else:
        filt.append("[0]anull[vz]"); mix = ["[vz]"]
    efeitos = []
    if cfg.get("whoosh"):
        for a, _ in cortes[1:]:
            efeitos.append((cfg["whoosh"], a - 0.18, cfg.get("whoosh_volume", 0.3)))
    if cfg.get("pop"):
        dest = {limpo(w) for d in cfg.get("destaques_som", []) for w in d.split()}
        for p in palavras:
            if limpo(p["texto"]) in dest:
                efeitos.append((cfg["pop"], p["inicio"], cfg.get("pop_volume", 0.25)))
    for arq, t0, v in efeitos:
        ent += ["-i", str(base / arq)]
        ms = max(0, int(t0 * 1000))
        filt.append(f"[{k}]volume={v},adelay={ms}|{ms}[e{k}]"); mix.append(f"[e{k}]"); k += 1
    filt.append("".join(mix) + f"amix=inputs={len(mix)}:normalize=0,atrim=0:{total:.3f},"
                "loudnorm=I=-14:TP=-1.5:LRA=11[out]")
    run(["ffmpeg", "-y", *ent, "-filter_complex", ";".join(filt), "-map", "[out]", "-ar", "48000", "-ac", "2", str(saida_audio)])


# ------------------------------------------------------------------ principal
def main(cfg_path, previa=False):
    cfg_path = Path(cfg_path).resolve(); base = cfg_path.parent
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    tmp = base / "_tmp"; tmp.mkdir(exist_ok=True)
    voz, palavras, total = montar_voz(cfg, base, tmp)
    cenas = cfg["cenas"]
    cortes = cortes_das_cenas(cenas, palavras, total)
    (tmp / "palavras.json").write_text(json.dumps(palavras, ensure_ascii=False, indent=0), encoding="utf-8")
    ass = tmp / "legenda.ass"
    ass.write_text(gerar_ass(cfg, palavras, cenas, cortes, total), encoding="utf-8")
    audio = tmp / "audio.wav"
    mixar(cfg, base, voz, palavras, cortes, total, audio)

    saida = base / cfg["saida"]
    fdir = base / cfg.get("fontes_dir", "fontes")
    # caminhos relativos no filtro evitam o problema do "C:" no Windows
    filtro = "ass=_tmp/legenda.ass" + (f":fontsdir={fdir.relative_to(base).as_posix()}" if fdir.exists() else "")
    ff = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                           "-r", str(FPS), "-i", "-", "-i", str(audio), "-vf", filtro, "-c:v", "libx264",
                           "-preset", "veryfast" if previa else "medium", "-crf", "26" if previa else "18",
                           "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart",
                           str(saida)], stdin=subprocess.PIPE, cwd=str(base))
    for k, (c, (a, b)) in enumerate(zip(cenas, cortes)):
        n = int(round(b * FPS)) - int(round(a * FPS))
        zoom = c.get("zoom", 0.08)
        fonte = Fonte(base, c, n, 1 + abs(zoom) + 0.01)
        for q in range(n):
            f = q / max(1, n - 1)
            z = 1 + (zoom * f if zoom >= 0 else -zoom * (1 - f))
            if q < 5:  # "punch" curto no corte
                z *= 1 + 0.04 * (1 - q / 5)
            img = fonte.quadro()
            cw, ch = fonte.SW / z, fonte.SH / z
            dx = (fonte.SW - cw) / 2 + c.get("pan_x", 0) * (f - 0.5) * (fonte.SW - cw)
            dy = (fonte.SH - ch) / 2
            ff.stdin.write(img.resize((W, H), Image.BILINEAR, box=(dx, dy, dx + cw, dy + ch)).tobytes())
        if fonte.proc:
            fonte.proc.kill()
    ff.stdin.close(); ff.wait()
    print(json.dumps({"saida": str(saida), "duracao_s": round(total, 2),
                      "cenas": [[round(a, 2), round(b - a, 2), c["midia"]] for c, (a, b) in zip(cenas, cortes)]},
                     ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1], "--previa" in sys.argv)
