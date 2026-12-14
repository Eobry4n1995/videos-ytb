# Montador do Bicho Nexo (estilo do reel do axolote)

- `montar_reel_v2.py projeto.json [--previa]`: monta o reel vertical 1080x1920 com clipes/fotos, narração frase por frase (tempos por palavra do Whisper), legenda de até 3 palavras com destaque amarelo, título no canto, crédito em cada cena, trilha com ducking, whoosh nos cortes e pop nas palavras-chave.
- `gerar_trilha.py <pasta>`: gera trilha.wav, whoosh.wav e pop.wav originais (por código, sem direitos autorais). Mude a semente/progressão para variar.
- Exemplo de projeto: `../axolote/projeto-exemplo.json`.
