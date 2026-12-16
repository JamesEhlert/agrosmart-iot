#!/usr/bin/env python3
"""Esquema elétrico da estação AgroSmart V5: gerador e verificador (só biblioteca padrão).

  python3 esquema.py gerar       grava ../esquema-eletrico.svg a partir de ligacoes.json
  python3 esquema.py verificar   confere (usado no CI):
      1. cada GPIO de ligacoes.json é igual ao #define de firmware .../config/board_pins.h,
         e todo pino definido no firmware está no esquema;
      2. cada endereço I²C é igual à constante de firmware .../hal/i2c_bus.h;
      3. o SVG guardado é exatamente o que o gerador produz hoje (ninguém editou à mão);
      4. o diagrama de energia e bateria de reserva (energia.py verificar, mesma pasta).

A fonte da verdade é o firmware. Mudou um pino? Atualize ligacoes.json, rode "gerar" e commite os dois.
"""
from __future__ import annotations

import html
import json
import os
import re
import sys

AQUI = os.path.dirname(os.path.abspath(__file__))
SVG = os.path.normpath(os.path.join(AQUI, "..", "esquema-eletrico.svg"))
W, H = 1560, 1160
COR = {"5v": "#c62828", "3v3": "#ef6c00", "gnd": "#37474f", "i2c": "#6a1b9a", "spi": "#00838f",
       "ana": "#2e7d32", "dig": "#1565c0", "ac": "#ad1457", "opt": "#78909c", "tinta": "#1f2933",
       "caixa": "#f6f8fa", "borda": "#8fa1b3", "suave": "#52606d"}
FONTE = "Inter, 'Segoe UI', Helvetica, Arial, sans-serif"


class Desenho:
    def __init__(self):
        self.p: list[str] = []

    def add(self, s):
        self.p.append(s)

    def texto(self, x, y, t, tam=13, peso=400, cor=None, ancora="start", italico=False):
        st = ' font-style="italic"' if italico else ""
        self.add(f'<text x="{x}" y="{y}" font-size="{tam}" font-weight="{peso}" fill="{cor or COR["tinta"]}" '
                 f'text-anchor="{ancora}"{st}>{html.escape(str(t))}</text>')

    def fio(self, pts, cor, larg=2.2, traco=None):
        d = " ".join(f"{x},{y}" for x, y in pts)
        tr = f' stroke-dasharray="{traco}"' if traco else ""
        self.add(f'<polyline points="{d}" fill="none" stroke="{cor}" stroke-width="{larg}" '
                 f'stroke-linejoin="round" stroke-linecap="round"{tr}/>')

    def no(self, x, y, cor):
        self.add(f'<circle cx="{x}" cy="{y}" r="4" fill="{cor}"/>')

    def caixa(self, x, y, w, h, titulo, sub=None, fundo=None, borda=None, traco=None, tam=14):
        tr = f' stroke-dasharray="{traco}"' if traco else ""
        self.add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="8" fill="{fundo or COR["caixa"]}" '
                 f'stroke="{borda or COR["borda"]}" stroke-width="1.6"{tr}/>')
        if titulo:
            self.texto(x + w / 2, y + 21, titulo, tam, 700, ancora="middle")
        if sub:
            self.texto(x + w / 2, y + 38, sub, 11.5, 400, COR["suave"], "middle")

    def etiqueta(self, x, y, rotulo, cor, larg=None):
        """Etiqueta de rede (3V3, 5V, GND): o ponto (x, y) é o centro da borda esquerda."""
        w = larg or (10 + 8 * len(rotulo))
        self.add(f'<rect x="{x}" y="{y - 9}" width="{w}" height="18" rx="9" fill="{cor}"/>')
        self.texto(x + w / 2, y + 4, rotulo, 11, 700, "#ffffff", "middle")
        return w

    def terra(self, x, y, cor=None):
        c = cor or COR["gnd"]
        self.fio([(x, y), (x, y + 8)], c)
        for i, m in enumerate((11, 7, 3)):
            self.add(f'<line x1="{x - m}" y1="{y + 8 + i * 5}" x2="{x + m}" y2="{y + 8 + i * 5}" stroke="{c}" stroke-width="2.2"/>')

    def capacitor_v(self, x, y1, y2, rotulo, lado="direita"):
        """Capacitor vertical ligando a linha y1 à linha y2."""
        m = (y1 + y2) / 2
        self.fio([(x, y1), (x, m - 4)], COR["tinta"], 1.8)
        self.fio([(x, m + 4), (x, y2)], COR["tinta"], 1.8)
        for yy in (m - 4, m + 4):
            self.add(f'<line x1="{x - 10}" y1="{yy}" x2="{x + 10}" y2="{yy}" stroke="{COR["tinta"]}" stroke-width="2.4"/>')
        if lado == "direita":
            self.texto(x + 15, m + 4, rotulo, 11)
        else:
            self.texto(x - 15, m + 4, rotulo, 11, ancora="end")

    def resistor_h(self, x1, x2, y, cor, traco=None):
        tr = f' stroke-dasharray="{traco}"' if traco else ""
        self.add(f'<rect x="{x1}" y="{y - 7}" width="{x2 - x1}" height="14" fill="#ffffff" stroke="{cor}" stroke-width="1.8"{tr}/>')

    def resistor_v(self, x, y1, y2, cor, traco=None):
        tr = f' stroke-dasharray="{traco}"' if traco else ""
        self.add(f'<rect x="{x - 7}" y="{y1}" width="14" height="{y2 - y1}" fill="#ffffff" stroke="{cor}" stroke-width="1.8"{tr}/>')

    def botao(self, x1, x2, y, cor):
        """Botão de pressão normalmente aberto entre x1 e x2."""
        for xx in (x1, x2):
            self.add(f'<circle cx="{xx}" cy="{y}" r="4" fill="#ffffff" stroke="{cor}" stroke-width="2"/>')
        self.add(f'<line x1="{x1 - 2}" y1="{y - 11}" x2="{x2 + 2}" y2="{y - 11}" stroke="{cor}" stroke-width="2.2"/>')
        self.add(f'<line x1="{(x1 + x2) / 2}" y1="{y - 11}" x2="{(x1 + x2) / 2}" y2="{y - 20}" stroke="{cor}" stroke-width="2.2"/>')


def carregar():
    with open(os.path.join(AQUI, "ligacoes.json"), encoding="utf-8") as fh:
        return json.load(fh)


def gerar_svg(d) -> str:
    g, i2c, comp = d["gpio"], d["i2c"], d["componentes"]

    def n(nome):
        return f'GPIO{g[nome]["gpio"]}'

    def val(ref):
        marca = " *" if comp[ref].get("confirmar") else (" †" if comp[ref].get("recomendado") else "")
        return comp[ref]["valor"] + marca

    s = Desenho()
    s.add(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
          f'font-family="{FONTE}" role="img" aria-labelledby="t d">')
    s.add('<title id="t">AgroSmart V5: esquema elétrico da estação</title>')
    s.add('<desc id="d">ESP32 DevKit V1 no centro. À direita, os módulos I2C (relógio, sensor de ar e pressão, '
          'display), o cartão microSD por SPI e os quatro sensores analógicos. À esquerda, a fonte de 5 V, os '
          'botões, o divisor opcional da bateria e o módulo relé que liga a válvula no lado de 220 V.</desc>')
    s.add(f'<rect width="{W}" height="{H}" fill="#ffffff"/>')

    # ---------------------------------------------------------------- título e legenda
    s.texto(40, 46, "AgroSmart V5 · Esquema elétrico da estação", 23, 800)
    s.texto(40, 70, f'Ligações que o firmware {d["firmware_de_referencia"]} espera. Gerado de ligacoes.json; '
            "GPIOs e endereços I²C conferidos contra o código no CI.", 13, 400, COR["suave"])
    leg = [("5 V", "5v"), ("3,3 V", "3v3"), ("GND", "gnd"), ("I²C", "i2c"), ("SPI", "spi"),
           ("analógico", "ana"), ("digital", "dig"), ("220 V CA", "ac"), ("opcional", "opt")]
    x = 790
    for rot, k in leg:
        tr = ' stroke-dasharray="6 5"' if k == "opt" else ""
        s.add(f'<line x1="{x}" y1="42" x2="{x + 26}" y2="42" stroke="{COR[k]}" stroke-width="{4 if k == "ac" else 3}"{tr}/>')
        s.texto(x + 32, 46, rot, 12)
        x += 44 + 7 * len(rot)

    # ---------------------------------------------------------------- ESP32
    ex, ew, ey, eh = 640, 220, 120, 810
    s.caixa(ex, ey, ew, eh, d["placa"], "regulador de 3,3 V na própria placa", "#eef6ee", "#2e7d32", tam=15)
    s.texto(ex + ew / 2, ey - 12, "Wi-Fi → AWS IoT Core (MQTT com TLS mútuo)", 12, 600, COR["dig"], "middle")
    xd, xe = ex + ew, ex

    def pino_d(y, rot):
        s.texto(xd - 10, y + 4, rot, 12.5, 600, ancora="end")

    def pino_e(y, rot):
        s.texto(xe + 10, y + 4, rot, 12.5, 600)

    # ---------------------------------------------------------------- I²C (direita, em cima)
    mx, mw = 1160, 350
    ysda, yscl = 190, 214
    pino_d(ysda, f'{n("PIN_I2C_SDA")} · SDA')
    pino_d(yscl, f'{n("PIN_I2C_SCL")} · SCL')
    xsda, xscl = 1000, 1034
    mods = [("RTC DS3231", f'relógio com bateria · I²C {i2c["I2C_ADDR_RTC"]["endereco"]}', 120),
            ("AHT20 + BMP280", f'ar e pressão · I²C {i2c["I2C_ADDR_AHT"]["endereco"]} e '
             f'{i2c["I2C_ADDR_BMP_A"]["endereco"]}/{i2c["I2C_ADDR_BMP_B"]["endereco"]}', 222),
            ("OLED SSD1306 128×64", f'painel local · I²C {i2c["I2C_ADDR_OLED"]["endereco"]}', 324)]
    taps = []
    for tit, sub, y in mods:
        s.caixa(mx, y, mw, 86, tit, sub)
        ya, yb = y + 54, y + 74
        s.texto(mx + 10, ya + 4, "SDA", 11.5, 600)
        s.texto(mx + 10, yb + 4, "SCL", 11.5, 600)
        wv = s.etiqueta(mx + mw - 96, y + 64, "3V3", COR["3v3"])
        s.etiqueta(mx + mw - 96 + wv + 6, y + 64, "GND", COR["gnd"])
        taps.append((ya, yb))
    s.fio([(xd, ysda), (xsda, ysda)], COR["i2c"])
    s.fio([(xd, yscl), (xscl, yscl)], COR["i2c"])
    s.fio([(xsda, taps[0][0]), (xsda, taps[-1][0])], COR["i2c"])
    s.fio([(xscl, taps[0][1]), (xscl, taps[-1][1])], COR["i2c"])
    for ya, yb in taps:
        s.fio([(xsda, ya), (mx, ya)], COR["i2c"])
        s.fio([(xscl, yb), (mx, yb)], COR["i2c"])
        s.no(xsda, ya, COR["i2c"])
        s.no(xscl, yb, COR["i2c"])
    s.no(xsda, ysda, COR["i2c"])
    s.no(xscl, yscl, COR["i2c"])
    s.texto((xd + mx) / 2, taps[-1][1] + 26, "barramento I²C: módulos em paralelo", 11, 400, COR["i2c"], "middle", True)

    # ---------------------------------------------------------------- SPI / microSD
    sy = 440
    s.caixa(mx, sy, mw, 150, "Módulo microSD", "fila durável das leituras · FAT32")
    spi = [("PIN_SPI_SCK", "SCK"), ("PIN_SPI_MISO", "MISO"), ("PIN_SPI_MOSI", "MOSI"), ("SD_CS_PIN", "CS")]
    for k, (nome, sinal) in enumerate(spi):
        y = sy + 56 + k * 24
        pino_d(y, f"{n(nome)} · {sinal}")
        s.fio([(xd, y), (mx, y)], COR["spi"])
        s.texto(mx + 10, y + 4, sinal, 11.5, 600)
    wv = s.etiqueta(mx + mw - 96, sy + 62, "3V3", COR["3v3"])
    s.etiqueta(mx + mw - 96 + wv + 6, sy + 62, "GND", COR["gnd"])
    s.texto(mx + mw - 14, sy + 100, f'C3 {val("C3")} + C4 {val("C4")}', 11, 600, ancora="end")
    s.texto(mx + mw - 14, sy + 116, "entre VCC e GND, soldados no módulo", 11, 400, COR["suave"], "end")
    s.texto(mx + mw - 14, sy + 132, "(seguram a tensão na gravação)", 11, 400, COR["suave"], "end")

    # ---------------------------------------------------------------- sensores analógicos
    ana = [("PIN_SOLO", "calibrado no site (seco/úmido)"), ("PIN_CHUVA", "fecha a válvula se chover"),
           ("PIN_UV", "índice UV"), ("PIN_LUZ", "luminosidade")]
    for k, (nome, sub) in enumerate(ana):
        y = 628 + k * 78
        s.caixa(mx, y, mw, 70, g[nome]["modulo"], sub)
        yp = y + 32
        pino_d(yp, f"{n(nome)} · ADC1")
        s.fio([(xd, yp), (mx, yp)], COR["ana"])
        s.texto(mx + 10, yp + 4, "AO", 11.5, 600)
        wv = s.etiqueta(mx + mw - 96, y + 54, "3V3", COR["3v3"])
        s.etiqueta(mx + mw - 96 + wv + 6, y + 54, "GND", COR["gnd"])
    s.texto(mx, 960, f'C5 {val("C5")} + C6 {val("C6")} entre 3,3 V e GND,', 11.5, 600)
    s.texto(mx, 976, "perto do conector dos sensores (referência estável para o ADC)", 11, 400, COR["suave"])

    # ---------------------------------------------------------------- alimentação (esquerda, em cima)
    y5, y33, yg = 190, 238, 286
    s.caixa(60, 112, 170, 208, f'Fonte {comp["FONTE"]["valor"]}', "USB-C ou borne de 5 V")
    s.texto(220, y5 + 4, "+5 V", 12, 700, COR["5v"], "end")
    s.texto(220, yg + 4, "GND", 12, 700, COR["gnd"], "end")
    s.texto(145, 232, "não usar o jack de 12 V", 11, 400, COR["suave"], "middle", True)
    s.texto(145, 248, "(regulador linear aquece)", 11, 400, COR["suave"], "middle", True)
    pino_e(y5, "VIN (5 V)")
    pino_e(y33, "3V3 (saída)")
    pino_e(yg, "GND")
    s.fio([(230, y5), (xe, y5)], COR["5v"])
    s.fio([(230, yg), (xe, yg)], COR["gnd"])
    s.fio([(xe, y33), (xe - 40, y33)], COR["3v3"])
    s.etiqueta(xe - 40 - 44, y33, "3V3", COR["3v3"], 44)
    s.texto(xe - 40, y33 + 26, "para os módulos", 11, 400, COR["3v3"], "end", True)
    s.capacitor_v(330, y5, yg, "")
    s.capacitor_v(364, y5, yg, "")
    for xx in (330, 364):
        s.no(xx, y5, COR["5v"])
        s.no(xx, yg, COR["gnd"])
    s.texto(384, 226, f'C1 {val("C1")}', 11.5, 600)
    s.texto(384, 242, f'C2 {val("C2")}', 11.5, 600)
    s.texto(384, 258, "junto ao JD-VCC do relé", 11, 400, COR["suave"], italico=True)

    # ---------------------------------------------------------------- botões, LED e bateria (esquerda, meio)
    for nome, y, rot, uso in (("PIN_BTN_DISPLAY", 366, "Botão do display", "toque: acende 5 min / apaga"),
                              ("PIN_BTN_IRRIGATION", 440, "Botão de irrigação", "segurar 1 s: liga · toque: desliga")):
        pino_e(y, n(nome))
        s.fio([(xe, y), (556, y)], COR["dig"])
        s.botao(520, 552, y, COR["dig"])
        s.fio([(516, y), (480, y)], COR["dig"])
        s.terra(480, y)
        s.texto(462, y - 12, rot, 11.5, 700, ancora="end")
        s.texto(462, y + 3, uso, 11, 400, ancora="end")
        s.texto(462, y + 18, "pino → GND · pull-up interno", 11, 400, COR["suave"], "end")
    yl = 510
    pino_e(yl, n("PIN_VALVE_STATUS_LED"))
    s.fio([(xe, yl), (590, yl)], COR["dig"])
    s.add(f'<circle cx="582" cy="{yl}" r="7" fill="#42a5f5" stroke="{COR["dig"]}" stroke-width="1.6"/>')
    s.texto(566, yl + 4, "LED azul da própria DevKit: aceso = válvula aberta", 11.5, 600, ancora="end")
    yb = 580
    pino_e(yb, f'{n("PIN_BATTERY")} (VP)')
    tr = "6 5"
    s.fio([(xe, yb), (540, yb)], COR["opt"], traco=tr)
    s.no(540, yb, COR["opt"])
    s.resistor_h(470, 520, yb, COR["opt"], tr)
    s.fio([(520, yb), (540, yb)], COR["opt"], traco=tr)
    s.fio([(470, yb), (440, yb)], COR["opt"], traco=tr)
    s.texto(434, yb + 4, "bateria +", 11.5, 600, COR["opt"], "end")
    s.texto(495, yb - 12, f'R1 {val("R1")}', 11, 400, COR["opt"], "middle")
    s.resistor_v(540, yb + 12, yb + 44, COR["opt"], tr)
    s.fio([(540, yb), (540, yb + 12)], COR["opt"], traco=tr)
    s.terra(540, yb + 44, COR["opt"])
    s.texto(556, yb + 32, f'R2 {val("R2")}', 11, 400, COR["opt"])
    s.texto(434, yb + 22, "opcional · máx. ~3,1 V no pino", 11, 400, COR["opt"], "end", True)

    # ---------------------------------------------------------------- relé (esquerda, embaixo)
    rx, ry, rw, rh = 320, 676, 270, 174
    yv = 744
    xc, xn = rx + 50, rx + rw - 28
    s.caixa(rx, ry, rw, rh, "Módulo relé 5 V optoacoplado", "ativo em LOW · jumper JD-VCC removido")
    pino_e(yv, f'{n("PIN_VALVE")} · relé')
    s.fio([(xe, yv), (rx + rw, yv)], COR["dig"])
    s.texto(rx + rw - 10, yv + 4, "IN1", 11.5, 600, ancora="end")
    wv = s.etiqueta(rx + rw / 2 - 56, yv + 32, "VCC 3V3", COR["3v3"], 66)
    s.etiqueta(rx + rw / 2 - 56 + wv + 6, yv + 32, "GND", COR["gnd"])
    s.texto(rx + 10, yv + 4, "JD-VCC (5 V)", 11.5, 600)
    s.fio([(258, y5), (258, yv), (rx, yv)], COR["5v"])
    s.no(258, y5, COR["5v"])
    s.texto(xc, ry + rh - 26, "COM1", 11.5, 700, COR["ac"], "middle")
    s.texto(xn, ry + rh - 26, "NA1", 11.5, 700, COR["ac"], "middle")
    s.texto((xc + xn) / 2, ry + rh - 26, "NF1: não usar", 11, 400, COR["suave"], "middle", True)
    s.texto(rx + rw / 2, ry + rh - 10, f'K1 {comp["K1"]["valor"]}', 11, 400, COR["suave"], "middle")

    # ---------------------------------------------------------------- lado de 220 V
    ax, ay, aw, ah = 40, 880, 590, 254
    s.add(f'<rect x="{ax}" y="{ay}" width="{aw}" height="{ah}" rx="10" fill="#fdf1f5" stroke="{COR["ac"]}" '
          f'stroke-width="1.8" stroke-dasharray="9 6"/>')
    s.texto(ax + 14, ay + 22, "Lado de 220 V CA", 14, 800, COR["ac"])
    yf, yn = 940, 1030
    s.texto(ax + 14, yf + 4, "Fase", 12.5, 700, COR["ac"])
    s.texto(ax + 14, yn + 4, "Neutro", 12.5, 700, COR["ac"])
    s.fio([(ax + 64, yf), (130, yf)], COR["ac"], 3.4)
    s.fio([(ax + 64, yn), (130, yn)], COR["ac"], 3.4)
    s.add(f'<rect x="130" y="{yf - 26}" width="74" height="{yn - yf + 52}" rx="6" fill="#ffffff" stroke="{COR["ac"]}" stroke-width="1.8"/>')
    s.texto(167, (yf + yn) / 2 - 3, "DR", 13, 800, COR["ac"], "middle")
    s.texto(167, (yf + yn) / 2 + 13, comp["DR"]["valor"], 11.5, 400, COR["ac"], "middle")
    s.fio([(204, yf), (246, yf)], COR["ac"], 3.4)
    s.add(f'<rect x="246" y="{yf - 8}" width="58" height="16" fill="#ffffff" stroke="{COR["ac"]}" stroke-width="1.8"/>')
    s.fio([(246, yf), (304, yf)], COR["ac"], 1.4)
    s.texto(275, yf - 14, f'F1 {val("F1")}', 11, 600, COR["ac"], "middle")
    s.fio([(304, yf), (xc, yf), (xc, ry + rh)], COR["ac"], 3.4)
    s.fio([(xn, ry + rh), (xn, yf + 26)], COR["ac"], 3.4)
    vx, vw = 440, 150
    s.add(f'<rect x="{vx}" y="{yf + 26}" width="{vw}" height="46" rx="6" fill="#ffffff" stroke="{COR["ac"]}" stroke-width="1.8"/>')
    s.texto(vx + vw / 2, yf + 46, "Válvula solenoide", 12.5, 700, COR["ac"], "middle")
    s.texto(vx + vw / 2, yf + 62, "220 V CA · contato NA", 11, 400, COR["ac"], "middle")
    s.fio([(xn, yf + 72), (xn, yn)], COR["ac"], 3.4)
    s.fio([(xn, yn), (204, yn)], COR["ac"], 3.4)
    xr = vx - 40
    s.fio([(xn, yf + 12), (xr, yf + 12), (xr, yf + 36)], COR["ac"], 1.8)
    s.add(f'<rect x="{xr - 9}" y="{yf + 36}" width="18" height="34" fill="#ffffff" stroke="{COR["ac"]}" stroke-width="1.8"/>')
    s.fio([(xr - 13, yf + 64), (xr + 13, yf + 42)], COR["ac"], 1.4)
    s.fio([(xr, yf + 70), (xr, yn)], COR["ac"], 1.8)
    s.no(xn, yf + 12, COR["ac"])
    s.no(xr, yn, COR["ac"])
    s.texto(xr - 16, yf + 50, "RV1", 11, 700, COR["ac"], "end")
    s.texto(xr - 16, yf + 64, "varistor", 11, 400, COR["ac"], "end")
    s.texto(xr - 16, yf + 78, "275 V CA", 11, 400, COR["ac"], "end")
    s.texto(ax + 14, ay + ah - 50, "Isolado da lógica pelo optoacoplador e pelo contato do relé. Caixa IP65.", 11.5, 400, COR["ac"])
    s.texto(ax + 14, ay + ah - 33, "Tomada de 220 V entre duas fases: use dois canais do relé em série, um em cada fase.", 11.5, 400, COR["ac"])
    s.texto(ax + 14, ay + ah - 16, "Fios de rede só nos bornes do relé, longe da parte de baixa tensão.", 11.5, 400, COR["ac"])

    # ---------------------------------------------------------------- notas
    nx, ny = 700, 1004
    s.add(f'<rect x="{nx}" y="{ny}" width="{W - nx - 40}" height="116" rx="8" fill="#fffdf5" stroke="#e0c97a" stroke-width="1.4"/>')
    notas = ["Notas", "1. Todos os módulos usam os 3,3 V e o GND da DevKit (um ponto comum, ligação em estrela).",
             f'2. {n("PIN_VALVE")} fica em alta impedância no reset: o relé não pulsa no boot nem durante uma atualização.',
             "3. ADC1 (GPIO32 a GPIO36) funciona com o Wi-Fi ligado; por isso os sensores analógicos estão nele.",
             "4. Endereços I²C não podem repetir: o BMP280 é procurado em 0x76 e 0x77 na partida.",
             "† Recomendado, ainda não instalado na estação de referência."]
    for k, t in enumerate(notas):
        s.texto(nx + 14, ny + 22 + k * 17.5, t, 12 if k else 13, 700 if k == 0 else 400)
    s.add("</svg>")
    return "\n".join(s.p) + "\n"


def raiz_do_firmware():
    d = AQUI
    for _ in range(8):
        for rel in ("firmware/station/include", "firmware/include"):
            if os.path.isfile(os.path.join(d, rel, "config", "board_pins.h")):
                return os.path.join(d, rel)
        d = os.path.dirname(d)
    return None


def verificar() -> int:
    d = carregar()
    erros = []
    inc = raiz_do_firmware()
    if not inc:
        print("ERRO: não achei firmware/.../include/config/board_pins.h")
        return 1
    pinos = dict(re.findall(r"(?m)^\s*#define\s+((?:PIN_|SD_CS_PIN)\w*)\s+(\d+)\b",
                            open(os.path.join(inc, "config", "board_pins.h"), encoding="utf-8").read()))
    for nome, v in d["gpio"].items():
        if nome not in pinos:
            erros.append(f"{nome} está no esquema, mas não existe em board_pins.h")
        elif int(pinos[nome]) != v["gpio"]:
            erros.append(f"{nome}: esquema diz GPIO{v['gpio']}, firmware diz GPIO{pinos[nome]}")
    for nome in sorted(set(pinos) - set(d["gpio"])):
        erros.append(f"{nome} (GPIO{pinos[nome]}) existe no firmware e falta em ligacoes.json")
    usados = [v["gpio"] for v in d["gpio"].values()]
    for gp in sorted({x for x in usados if usados.count(x) > 1}):
        erros.append(f"GPIO{gp} aparece em mais de uma ligação")
    ends = {k: v.lower() for k, v in re.findall(r"\b(I2C_ADDR_\w+)\s*=\s*(0x[0-9A-Fa-f]{2})",
                                                open(os.path.join(inc, "hal", "i2c_bus.h"), encoding="utf-8").read())}
    for nome, v in d["i2c"].items():
        if nome not in ends:
            erros.append(f"{nome} está no esquema, mas não existe em i2c_bus.h")
        elif ends[nome] != v["endereco"].lower():
            erros.append(f"{nome}: esquema diz {v['endereco']}, firmware diz {ends[nome]}")
    for nome in sorted(set(ends) - set(d["i2c"])):
        erros.append(f"{nome} ({ends[nome]}) existe no firmware e falta em ligacoes.json")
    try:
        atual = open(SVG, encoding="utf-8").read()
    except OSError:
        atual = ""
    if atual != gerar_svg(d):
        erros.append("esquema-eletrico.svg não é o que o gerador produz: rode 'python3 esquema.py gerar' e commite")
    for e in erros:
        print("ERRO " + e)
    print(f"esquema elétrico: {len(d['gpio'])} GPIOs e {len(d['i2c'])} endereços I²C conferidos contra o firmware | com erro: {len(erros)}")
    return 1 if erros else 0


def main(argv):
    if len(argv) == 2 and argv[1] == "gerar":
        with open(SVG, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(gerar_svg(carregar()))
        print("gravado: " + os.path.relpath(SVG))
        return 0
    if len(argv) == 2 and argv[1] == "verificar":
        import energia  # diagrama de energia e bateria de reserva (energia.json → ../energia-reserva.svg)
        return verificar() | energia.verificar()
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
