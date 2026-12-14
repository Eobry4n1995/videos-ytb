"""Gera no PC as narrações com a voz clonada para os roteiros na fila do Bicho Nexo.

Roda pelo Agendador de Tarefas do Windows (a cada 20 min, à noite). Para cada
bicho-nexo/fila/AAAA-MM-DD/short_X/roteiro.json sem status "pronto":
  1. gera cada frase com o Chatterbox (voz clonada) em narracao/fNN.wav
  2. transcreve com Whisper (tempos por palavra) e confere o texto; refaz até 3 vezes
  3. grava fNN.palavras.json e status.json e faz commit local a cada frase
  4. no fim faz git push; se o push falhar, a próxima execução tenta de novo
Se for interrompido, retoma da frase onde parou (as frases prontas ficam no status.json).
Variáveis: BN_REPO (pasta do clone), BN_VOZ (wav de referência), BN_WHISPER_PY (python com faster-whisper).
"""
import datetime as dt, difflib, json, os, re, subprocess, sys, time, unicodedata
from pathlib import Path

REPO = Path(os.environ.get("BN_REPO", Path.home() / "Documents" / "CONECTORES" / "fila-bicho-nexo"))
VOZ = os.environ.get("BN_VOZ", str(Path.home() / "Documents" / "Narracoes" / "_vozes" / "bryan.wav"))
WHISPER_PY = os.environ.get("BN_WHISPER_PY", sys.executable)
AQUI = Path(__file__).resolve().parent
TRAVA = REPO / ".narrando.lock"
LOG = REPO.parent / "fila-bicho-nexo.log"


def log(*a):
    linha = f"{dt.datetime.now():%Y-%m-%d %H:%M:%S} " + " ".join(str(x) for x in a)
    print(linha, flush=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(linha + "\n")


def git(*args, check=True):
    return subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, text=True, check=check)


def norm(s):
    s = "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn")
    return re.sub(r"[^\w\s]", " ", s).split()


def nota(texto, reconhecido, chaves):
    a, b = norm(texto), norm(reconhecido)
    r = difflib.SequenceMatcher(None, a, b).ratio()
    faltam = [k for k in chaves if not set(norm(k)) <= set(b)]
    return r - 0.15 * len(faltam), faltam


def transcrever(wav):
    r = subprocess.run([WHISPER_PY, str(AQUI / "transcrever.py"), str(wav)], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(r.stderr[-800:])
    return json.loads(r.stdout)


def enviar():
    """Envia commits locais ainda não enviados. Devolve True se não sobrou nada para enviar."""
    for tent in range(4):
        git("pull", "--rebase", "-q", check=False)
        r = git("push", "-q", check=False)
        if r.returncode == 0:
            return True
        log("push falhou (tentativa", tent + 1, "):", r.stderr.strip()[-300:])
        time.sleep(20 * (tent + 1))
    return False


def atrasados():
    r = git("rev-list", "--count", "@{u}..HEAD", check=False)
    return int(r.stdout.strip() or 0) if r.returncode == 0 else 0


def salvar(d, st, msg):
    (d / "status.json").write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
    git("add", str(d))
    git("commit", "-q", "-m", msg, check=False)


def pendentes():
    hoje = dt.date.today().isoformat()
    for rot in sorted((REPO / "bicho-nexo" / "fila").glob("*/short_*/roteiro.json")):
        if rot.parent.parent.name < hoje:
            continue
        st = rot.parent / "status.json"
        if st.exists() and json.loads(st.read_text(encoding="utf-8")).get("estado") == "pronto":
            continue
        yield rot


def main():
    if TRAVA.exists() and time.time() - TRAVA.stat().st_mtime < 3 * 3600:
        log("outra execução em andamento; saindo"); return
    TRAVA.write_text(str(os.getpid()))
    try:
        git("pull", "--rebase", "-q", check=False)
        if atrasados():
            log("há", atrasados(), "commit(s) não enviados de uma execução anterior; enviando")
            log("envio ok" if enviar() else "ENVIO FALHOU de novo; tento na próxima execução")
        fila = list(pendentes())
        if not fila:
            log("nada na fila"); return
        import torch, torchaudio as ta
        from chatterbox.mtl_tts import ChatterboxMultilingualTTS
        modelo = ChatterboxMultilingualTTS.from_pretrained(device="cuda" if torch.cuda.is_available() else "cpu", t3_model="v3")
        for rot in fila:
            d = rot.parent; cfg = json.loads(rot.read_text(encoding="utf-8"))
            (d / "narracao").mkdir(exist_ok=True)
            stp = d / "status.json"
            st = json.loads(stp.read_text(encoding="utf-8")) if stp.exists() else {}
            if st.get("estado") != "gerando":
                st = {"estado": "gerando", "inicio": dt.datetime.now().isoformat(timespec="seconds"), "frases": [], "minutos": 0}
            feitas = {f["id"] for f in st["frases"]
                      if (d / "narracao" / f"{f['id']}.wav").exists() and (d / "narracao" / f"{f['id']}.palavras.json").exists()}
            st["frases"] = [f for f in st["frases"] if f["id"] in feitas]
            if feitas:
                log("retomando", d.parent.name, d.name, "com", len(feitas), "frase(s) já prontas")
            salvar(d, st, f"Narração voz bryan (início): {d.parent.name} {d.name}")
            enviar()  # o status "gerando" avisa a tarefa das 6h40 que está em andamento
            t0 = time.time()
            for i, fr in enumerate(cfg["frases"], 1):
                nome = fr.get("id") or f"f{i:02d}"
                if nome in feitas:
                    continue
                melhor = None
                for tent, (emo, cfgw) in enumerate([(0.6, 0.3), (0.5, 0.4), (0.7, 0.25)], 1):
                    wav = modelo.generate(fr["texto"], language_id="pt", audio_prompt_path=VOZ,
                                          exaggeration=emo, cfg_weight=cfgw)
                    tmp = d / "narracao" / f"{nome}_t{tent}.wav"
                    ta.save(str(tmp), wav.cpu(), modelo.sr)
                    tr = transcrever(tmp)
                    n, faltam = nota(fr["texto"], tr["texto"], fr.get("palavras_chave", []))
                    log(rot.parent.parent.name, d.name, nome, f"tentativa {tent}", f"nota {n:.2f}", "faltam", faltam, "|", tr["texto"])
                    if melhor is None or n > melhor[0]:
                        melhor = (n, tmp, tr, faltam, tent)
                    if n >= 0.9 and not faltam:
                        break
                n, tmp, tr, faltam, tent = melhor
                final = d / "narracao" / f"{nome}.wav"
                final.unlink(missing_ok=True); tmp.rename(final)
                for x in (d / "narracao").glob(f"{nome}_t*.wav"):
                    x.unlink()
                (d / "narracao" / f"{nome}.palavras.json").write_text(json.dumps(tr["palavras"], ensure_ascii=False), encoding="utf-8")
                st["frases"].append({"id": nome, "nota": round(n, 3), "tentativas": tent, "faltam": faltam, "reconhecido": tr["texto"]})
                st["minutos"] = round(st.get("minutos", 0) + (time.time() - t0) / 60, 1); t0 = time.time()
                salvar(d, st, f"Narração voz bryan: {d.parent.name} {d.name} {nome}")
            st.update(estado="pronto", fim=dt.datetime.now().isoformat(timespec="seconds"), levou_min=st.get("minutos"),
                      voz="bryan (Chatterbox, clonada)")
            salvar(d, st, f"Narração voz bryan pronta: {d.parent.name} {d.name}")
            if enviar():
                log("pronto e enviado:", d.parent.name, d.name, f"{st['levou_min']} min")
            else:
                log("PRONTO MAS NÃO ENVIADO:", d.parent.name, d.name, "- a próxima execução tenta enviar de novo")
    except Exception as e:  # noqa: BLE001
        log("ERRO", type(e).__name__, e)
        raise
    finally:
        TRAVA.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
