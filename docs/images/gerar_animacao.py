#!/usr/bin/env python3
"""Gera a animação "o caminho de um comando" (docs/images/command-flow.<idioma>.gif).

É uma ILUSTRAÇÃO do fluxo real, desenhada por código: não é gravação de tela e não usa dado de
ninguém. Cada legenda repete um fato documentado (regras de negócio, ADR 0002, arquitetura).
Precisa do Pillow e das fontes Inter (ou DejaVu):  python3 gerar_animacao.py
"""
from __future__ import annotations

import os

from PIL import Image, ImageDraw, ImageFont

AQUI = os.path.dirname(os.path.abspath(__file__))
E = 2                      # desenha em 2x e reduz (bordas suaves)
W, H = 960, 540
VERDE, VERDE_CLARO, AZUL = "#2e7d32", "#e8f5e9", "#1976d2"
TINTA, SUAVE, BORDA, PARADO = "#1f2933", "#7b8794", "#cbd2d9", "#f5f7fa"

TEXTOS = {
    "en": {
        "titulo": "One click, one valve action, and proof that it happened",
        "sub": "AgroSmart V5 · how a command travels (illustration of the real flow)",
        "nos": ["Browser\n(React)", "API Gateway\n+ authorizer", "Command\nfunction", "AWS IoT Core\nMQTT · mTLS",
                "ESP32\nstation", "Valve", "Firestore", "ACK\nfunction"],
        "aberta": "OPEN", "ida": "command", "volta": "confirmation",
        "ok": "Confirmed by the station  ≈ 1.2 s",
        "passos": [
            "A guest clicks “Start irrigation”. What happens before the water flows?",
            "1 · The click gets a unique command_id. Sending it twice can never open the valve twice.",
            "2 · The API checks the signed token (JWT). No valid token, no entry.",
            "3 · The function checks who owns the station, the rate limit and the 15-minute ceiling, then reserves the command_id.",
            "4 · The command goes to this station's own MQTT topic, over mutual TLS: one certificate per station.",
            "5 · The station refuses stale or repeated commands and checks the rain sensor before acting.",
            "6 · The relay switches in ≈ 44 ms. A local timer closes the valve even if the cloud disappears.",
            "7 · The station saves the confirmation (ACK) in flash memory before sending it. A reboot cannot lose it.",
            "8 · The ACK function records the result and returns a receipt. A repeated ACK is answered as “duplicate”.",
            "9 · The dashboard shows what the station did, not what the server hoped: about 1.2 s after the click.",
            "If the internet drops: the valve closes within 3 minutes and readings wait on the SD card. "
            "After a 12-hour outage, 1,528 of 1,528 arrived.",
        ],
    },
    "pt": {
        "titulo": "Um clique, uma ação na válvula, e a prova de que aconteceu",
        "sub": "AgroSmart V5 · o caminho de um comando (ilustração do fluxo real)",
        "nos": ["Navegador\n(React)", "API Gateway\n+ autorizador", "Função de\ncomandos", "AWS IoT Core\nMQTT · mTLS",
                "Estação\nESP32", "Válvula", "Firestore", "Função\nde ACK"],
        "aberta": "ABERTA", "ida": "comando", "volta": "confirmação",
        "ok": "Confirmado pela estação  ≈ 1,2 s",
        "passos": [
            "Um convidado clica em “Iniciar irrigação”. O que acontece antes de a água sair?",
            "1 · O clique ganha um command_id único. Enviar duas vezes nunca abre a válvula duas vezes.",
            "2 · A API confere o token assinado (JWT). Sem token válido, não entra.",
            "3 · A função confere o dono da estação, o limite de pedidos e o teto de 15 minutos, e reserva o command_id.",
            "4 · O comando vai para o tópico MQTT desta estação, com TLS mútuo: um certificado por estação.",
            "5 · A estação recusa comando velho ou repetido e olha o sensor de chuva antes de agir.",
            "6 · O relé liga em ≈ 44 ms. Um temporizador local fecha a válvula mesmo que a nuvem suma.",
            "7 · A estação grava a confirmação (ACK) na memória flash antes de enviar. Um reinício não a perde.",
            "8 · A função de ACK registra o resultado e devolve um recibo. ACK repetido recebe “duplicado”.",
            "9 · O painel mostra o que a estação fez, não o que o servidor esperava: cerca de 1,2 s depois do clique.",
            "Se a internet cair: a válvula fecha em até 3 minutos e as leituras esperam no cartão SD. "
            "Depois de 12 horas fora, chegaram 1.528 de 1.528.",
        ],
    },
}
# duração de cada quadro, em ms (mesma ordem dos passos)
DURACAO = [1900, 2000, 1800, 2300, 2000, 2000, 2000, 2100, 2100, 2400, 3400]


def fonte(peso, tam):
    for base in ("/usr/share/fonts/opentype/inter/Inter-%s.otf", "/usr/share/fonts/truetype/inter/Inter-%s.ttf"):
        p = base % peso
        if os.path.exists(p):
            return ImageFont.truetype(p, tam * E)
    alt = "/usr/share/fonts/truetype/dejavu/DejaVuSans%s.ttf" % ("-Bold" if peso in ("Bold", "SemiBold") else "")
    return ImageFont.truetype(alt, tam * E)


def quebrar(d, texto, f, largura):
    linhas, atual = [], ""
    for palavra in texto.split(" "):
        teste = (atual + " " + palavra).strip()
        if d.textlength(teste, font=f) <= largura * E:
            atual = teste
        else:
            linhas.append(atual)
            atual = palavra
    return linhas + [atual]


# geometria: 6 colunas; linha de cima = comando (ida), linha de baixo = confirmação (volta)
CX = [88, 245, 402, 559, 716, 873]
BW, Y1, Y2, BH = 132, 150, 268, 68
#            nome_idx, coluna, y_topo, altura
CAIXAS = {"nav": (0, 0, Y1, Y2 - Y1 + BH), "api": (1, 1, Y1, BH), "cmd": (2, 2, Y1, BH), "iot": (3, 3, Y1, Y2 - Y1 + BH),
          "esp": (4, 4, Y1, Y2 - Y1 + BH), "val": (5, 5, Y1, BH), "fs": (6, 1, Y2, BH), "ack": (7, 2, Y2, BH)}
SETAS_IDA = [("nav", "api"), ("api", "cmd"), ("cmd", "iot"), ("iot", "esp"), ("esp", "val")]
SETAS_VOLTA = [("esp", "iot"), ("iot", "ack"), ("ack", "fs"), ("fs", "nav")]
# por passo: (caixa em destaque, nº de setas de ida acesas, nº de setas de volta acesas, válvula aberta?)
ESTADO = [(None, 0, 0, False), ("nav", 0, 0, False), ("api", 1, 0, False), ("cmd", 2, 0, False), ("iot", 3, 0, False),
          ("esp", 4, 0, False), ("val", 5, 0, True), ("esp", 5, 1, True), ("ack", 5, 3, True), ("nav", 5, 4, True),
          (None, 5, 4, True)]


def seta(d, x1, x2, y, cor, larg=3):
    d.line([(x1 * E, y * E), (x2 * E, y * E)], fill=cor, width=larg * E)
    s = 1 if x2 > x1 else -1
    d.polygon([(x2 * E, y * E), ((x2 - 9 * s) * E, (y - 6) * E), ((x2 - 9 * s) * E, (y + 6) * E)], fill=cor)


def quadro(t, passo):
    im = Image.new("RGB", (W * E, H * E), "#ffffff")
    d = ImageDraw.Draw(im)
    destaque, n_ida, n_volta, aberta = ESTADO[passo]
    d.text((40 * E, 28 * E), t["titulo"], font=fonte("Bold", 25), fill=TINTA)
    d.text((40 * E, 66 * E), t["sub"], font=fonte("Regular", 14), fill=SUAVE)
    d.text((40 * E, (Y1 - 34) * E), t["ida"] + "  →", font=fonte("SemiBold", 13), fill=VERDE)
    d.text(((W - 40) * E, (Y2 + BH + 12) * E), "←  " + t["volta"], font=fonte("SemiBold", 13), fill=AZUL, anchor="ra")

    visitadas = {"nav"} if passo >= 1 else set()
    for a, b in SETAS_IDA[:n_ida]:
        visitadas |= {a, b}
    for a, b in SETAS_VOLTA[:n_volta]:
        visitadas |= {a, b}
    for k, (a, b) in enumerate(SETAS_IDA):
        seta(d, CX[CAIXAS[a][1]] + BW / 2 + 3, CX[CAIXAS[b][1]] - BW / 2 - 3, Y1 + BH / 2, VERDE if k < n_ida else BORDA)
    for k, (a, b) in enumerate(SETAS_VOLTA):
        seta(d, CX[CAIXAS[a][1]] - BW / 2 - 3, CX[CAIXAS[b][1]] + BW / 2 + 3, Y2 + BH / 2, AZUL if k < n_volta else BORDA)

    for nome, (idx, col, y, h) in CAIXAS.items():
        x = CX[col] - BW / 2
        ativo, visto = nome == destaque, nome in visitadas
        fundo = VERDE_CLARO if ativo else ("#ffffff" if visto else PARADO)
        borda, larg = (VERDE, 4) if ativo else ((VERDE, 2) if visto else (BORDA, 2))
        cor_txt = TINTA if (ativo or visto) else SUAVE
        if nome == "val" and aberta:
            fundo, borda, cor_txt = AZUL, AZUL, "#ffffff"
        d.rounded_rectangle([x * E, y * E, (x + BW) * E, (y + h) * E], radius=12 * E, fill=fundo, outline=borda, width=larg * E)
        rot = t["nos"][idx] + ("\n" + t["aberta"] if nome == "val" and aberta else "")
        f = fonte("SemiBold", 13 if "\n" in rot else 14)
        d.multiline_text((CX[col] * E, (y + h / 2) * E), rot, font=f, fill=cor_txt, anchor="mm", align="center", spacing=5 * E)

    if passo >= 9:  # selo de confirmado, embaixo do navegador
        f = fonte("SemiBold", 13)
        x0, y0 = 22, Y2 + BH + 40
        wt = d.textlength("✓ " + t["ok"], font=f) / E
        d.rounded_rectangle([x0 * E, y0 * E, (x0 + wt + 24) * E, (y0 + 30) * E], radius=15 * E, fill=VERDE)
        d.text(((x0 + 12) * E, (y0 + 15) * E), "✓ " + t["ok"], font=f, fill="#ffffff", anchor="lm")

    # legenda
    y0 = 428
    d.rounded_rectangle([28 * E, y0 * E, (W - 28) * E, (H - 22) * E], radius=12 * E, fill="#f6f8fa", outline="#e1e5ea", width=E)
    f = fonte("Medium", 19)
    linhas = quebrar(d, t["passos"][passo], f, W - 100)
    yy = y0 + (H - 22 - y0) / 2 - (len(linhas) - 1) * 14
    for ln in linhas:
        d.text((W / 2 * E, yy * E), ln, font=f, fill=TINTA, anchor="mm")
        yy += 28
    # progresso
    for k in range(len(ESTADO)):
        cor = VERDE if k <= passo else BORDA
        d.ellipse([(W / 2 - 60 + k * 12 - 3) * E, (H - 14) * E, (W / 2 - 60 + k * 12 + 3) * E, (H - 8) * E], fill=cor)
    return im.resize((W, H), Image.LANCZOS)


def main():
    for idioma, t in TEXTOS.items():
        quadros = [quadro(t, p).convert("P", palette=Image.ADAPTIVE, colors=64) for p in range(len(ESTADO))]
        destino = os.path.join(AQUI, f"command-flow.{idioma}.gif")
        quadros[0].save(destino, save_all=True, append_images=quadros[1:], duration=DURACAO, loop=0, optimize=True, disposal=1)
        print(f"{os.path.basename(destino)}: {len(quadros)} quadros, {sum(DURACAO) / 1000:.1f} s, {os.path.getsize(destino) // 1024} KB")


if __name__ == "__main__":
    main()
