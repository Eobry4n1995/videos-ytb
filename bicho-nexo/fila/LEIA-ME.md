# Fila de narração do Bicho Nexo (voz clonada do Bryan)

1. Véspera (nuvem, ~19h50): a tarefa grava `fila/AAAA-MM-DD/short_A/roteiro.json` e `short_B/roteiro.json`:
   `{"titulo": "...", "frases": [{"id": "f01", "texto": "Frase exata.", "palavras_chave": ["axolote"]}]}`
2. Noite (PC do Bryan, Agendador do Windows a cada 20 min, 20h–6h): `pc/narrar_fila.py` gera `narracao/fNN.wav` + `fNN.palavras.json` e `status.json` com `"estado": "pronto"`.
3. 6h40 (nuvem): a tarefa diária lê `status.json`; se pronto, usa estes áudios no montador (`frases[].audio` e `.palavras`); se não, usa a voz sintética de reserva e avisa.
