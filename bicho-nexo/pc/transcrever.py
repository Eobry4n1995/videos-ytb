"""Transcreve um wav em pt com tempos por palavra. Saída JSON: {"texto", "palavras":[{texto,inicio,fim}]}."""
import json, os, sys
arq = sys.argv[1]
modelo_nome = os.environ.get("BN_WHISPER_MODELO", "small")
try:
    from faster_whisper import WhisperModel
    m = WhisperModel(modelo_nome, device="cpu", compute_type="int8")
    segs, _ = m.transcribe(arq, language="pt", word_timestamps=True, vad_filter=False)
    pal = [{"texto": w.word.strip(), "inicio": round(w.start, 3), "fim": round(w.end, 3)} for s in segs for w in (s.words or [])]
except ImportError:
    import whisper
    m = whisper.load_model(modelo_nome)
    r = m.transcribe(arq, language="pt", word_timestamps=True)
    pal = [{"texto": w["word"].strip(), "inicio": round(w["start"], 3), "fim": round(w["end"], 3)} for s in r["segments"] for w in s.get("words", [])]
print(json.dumps({"texto": " ".join(p["texto"] for p in pal), "palavras": pal}, ensure_ascii=False))
