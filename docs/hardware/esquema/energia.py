#!/usr/bin/env python3
"""Diagrama de energia e bateria de reserva da estação AgroSmart V5 (só biblioteca padrão).

  python3 energia.py gerar       grava ../energia-reserva.svg a partir de energia.json
  python3 energia.py verificar   confere (chamado também por "esquema.py verificar", que roda no CI):
      1. os GPIOs marcados "definido" são iguais aos #define de firmware .../config/board_pins.h,
         e os marcados "reservado" ainda não são usados por nenhum #define do firmware;
      2. toda ligação aponta para um trilho, um GPIO ou um componente que existe em energia.json,
         e todo componente aparece em pelo menos uma ligação;
      3. o SVG guardado é exatamente o que o gerador produz hoje (ninguém editou à mão).

A lista de ligações (energia.json) é a fonte da verdade do desenho: mudou um fio ou um valor?
Edite o JSON, rode "gerar" e commite os dois.
"""
from __future__ import annotations

import json
import os
import re
import sys

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
from esquema import COR, FONTE, Desenho, raiz_do_firmware  # noqa: E402

SVG = os.path.normpath(os.path.join(AQUI, "..", "energia-reserva.svg"))
W, H = 1770, 1180
TOMADA = COR["5v"]      # V_TOMADA
SIS = COR["dig"]        # V_SIS
BAT = COR["ana"]        # V_BAT
GND = COR["gnd"]
V33 = COR["3v3"]
SINAL = COR["spi"]
AC = COR["ac"]
RELE = COR["i2c"]       # V_RELE (Fonte 2)
GND_R = "#6d4c41"       # GND_RELE (isolado do GND da estação)
EXTERNOS = {"REDE", "ESP32"}   # pontas que não são peças da lista de componentes


def carregar():
    with open(os.path.join(AQUI, "energia.json"), encoding="utf-8") as fh:
        return json.load(fh)


def _cap_v(s, x, y1, y2, ym, cor):
    """Capacitor vertical entre y1 e y2, com as placas em ym."""
    s.fio([(x, y1), (x, ym - 4)], cor)
    s.fio([(x, ym + 4), (x, y2)], GND)
    for yy in (ym - 4, ym + 4):
        s.add(f'<line x1="{x - 10}" y1="{yy}" x2="{x + 10}" y2="{yy}" stroke="{COR["tinta"]}" stroke-width="2.4"/>')


def _fusivel_h(s, x1, x2, y, cor):
    s.add(f'<rect x="{x1}" y="{y - 8}" width="{x2 - x1}" height="16" rx="8" fill="#ffffff" stroke="{cor}" stroke-width="1.8"/>')
    s.add(f'<line x1="{x1 + 6}" y1="{y}" x2="{x2 - 6}" y2="{y}" stroke="{cor}" stroke-width="1.4"/>')


def _pilula_centro(s, xc, y, rotulo, cor):
    w = 10 + 8 * len(rotulo)
    s.etiqueta(xc - w / 2, y, rotulo, cor)


def _pilula_fim(s, x_fim, y, rotulo, cor):
    w = 10 + 8 * len(rotulo)
    s.etiqueta(x_fim - w, y, rotulo, cor)


def gerar_svg(d) -> str:
    c = d["componentes"]
    g = d["gpio"]
    gp_rede = f'GPIO{g["REDE_PRESENTE"]["gpio"]}'
    gp_bat = f'GPIO{g["PIN_BATTERY"]["gpio"]}'
    gp_rele = f'GPIO{g["PIN_VALVE"]["gpio"]}'
    s = Desenho()
    s.add(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
          f'font-family="{FONTE}" role="img" aria-labelledby="t d">')
    s.add('<title id="t">AgroSmart V5: energia e bateria de reserva</title>')
    s.add('<desc id="d">A fonte de 5 V da tomada alimenta o trilho V_TOMADA, de onde saem a bobina do relé, o sinal '
          'de rede presente e o carregador da bateria. Um diodo Schottky leva V_TOMADA ao trilho V_SIS, que alimenta '
          'o ESP32; o elevador da bateria chega no mesmo trilho e assume quando falta luz. Embaixo, o lado de 220 V: '
          'DR, fusível, contato do relé, válvula e varistor.</desc>')
    s.add(f'<rect width="{W}" height="{H}" fill="#ffffff"/>')
    s.texto(40, 46, "AgroSmart V5 · Energia e bateria de reserva", 23, 800)
    s.texto(40, 70, f"Projeto rev. {d['versao']} aprovado pelo titular (ainda não montado). Gerado de energia.json; GPIOs conferidos contra o firmware no CI.",
            13, 400, COR["suave"])
    s.texto(40, 96, "Com tomada: D1 conduz, o elevador fica em espera e a bateria carrega.", 12.5, 400, COR["tinta"])
    s.texto(40, 113, "Sem tomada: as duas fontes caem a 0 V (relé sem energia, válvula fechada) e o elevador mantém V_SIS.", 12.5, 400,
            COR["tinta"])
    # legenda
    x = 890
    for rot, cor in (("V_TOMADA", TOMADA), ("V_SIS", SIS), ("bateria", BAT), ("3,3 V", V33), ("GND", GND), ("sinal", SINAL),
                     ("220 V CA", AC), ("5V_R/GND_R", RELE)):
        s.fio([(x, 42), (x + 26, 42)], cor, 3)
        s.texto(x + 32, 46, rot, 12)
        x += 44 + 7.2 * len(rot)

    # ----- trilhos -----
    s.fio([(270, 150), (1175, 150)], TOMADA, 3)
    s.texto(290, 138, f"V_TOMADA · {d['trilhos']['V_TOMADA']['tensao']} · só existe com a tomada", 12, 700, TOMADA)
    s.fio([(1205, 150), (1540, 150), (1540, 290), (1580, 290)], SIS, 3)
    s.texto(1245, 138, "V_SIS · tomada ou bateria", 12, 700, SIS)
    s.fio([(230, 600), (1540, 600)], GND, 3)
    s.texto(250, 620, "GND · referência única (ligação em estrela num borne)", 12, 700, GND)

    # ----- fonte -----
    s.caixa(40, 330, 170, 120, "Fonte 1 · 5 V", c["FONTE"]["valor"])
    s.texto(202, 364, "+", 14, 700, TOMADA, "end")
    s.texto(202, 424, "−", 14, 700, GND, "end")
    s.texto(150, 443, "L", 12, 700, AC, "middle")
    s.texto(90, 443, "N", 12, 700, AC, "middle")
    s.texto(125, 392, "ajuste: 5,0 a 5,3 V", 11, 400, COR["suave"], "middle")
    s.fio([(210, 360), (270, 360), (270, 150)], TOMADA, 3)
    s.fio([(210, 420), (230, 420), (230, 600)], GND, 3)

    # ----- R6 (descarga) -----
    s.fio([(340, 150), (340, 340)], TOMADA)
    s.resistor_v(340, 340, 410, COR["tinta"])
    s.fio([(340, 410), (340, 600)], GND)
    s.texto(353, 379, f"R6 {c['R6']['valor']}", 11)
    s.texto(353, 393, "descarga", 10.5, 400, COR["suave"])
    s.no(340, 150, TOMADA)
    s.no(340, 600, GND)

    # ----- divisor de rede presente -----
    s.fio([(440, 150), (440, 230)], TOMADA)
    s.resistor_v(440, 230, 300, COR["tinta"])
    s.texto(453, 269, f"R1 {c['R1']['valor']}", 11)
    s.fio([(440, 300), (440, 450)], SINAL)
    s.resistor_v(440, 450, 520, COR["tinta"])
    # valor com "+" (dois em série) vai em duas linhas para não cruzar o fio do C5
    r2 = c['R2']['valor'].split(" + ")
    s.texto(453, 489 if len(r2) == 1 else 481, f"R2 {r2[0]}", 11)
    if len(r2) > 1:
        s.texto(453, 496, "+ " + " + ".join(r2[1:]), 11)
    s.fio([(440, 520), (440, 600)], GND)
    s.fio([(440, 380), (540, 380)], SINAL)
    _cap_v(s, 510, 380, 600, 545, SINAL)
    s.texto(523, 549, f"C5 {c['C5']['valor'].split()[0]} nF", 11)
    s.etiqueta(540, 380, gp_rede, SINAL)
    s.texto(540, 362, "rede presente", 10.5, 400, COR["suave"])
    for p, cor in (((440, 150), TOMADA), ((440, 380), SINAL), ((510, 380), SINAL), ((440, 600), GND), ((510, 600), GND)):
        s.no(*p, cor)

    # ----- U1: carregador + elevador -----
    s.caixa(620, 300, 200, 180, "HW-357B", "carregador 4056D + MT3608")
    s.texto(652, 292, "IN+", 11, 700, TOMADA, "end")
    s.texto(788, 292, "OUT+", 11, 700, SIS)
    s.texto(660, 472, "IN−", 11, 700, GND, "middle")
    s.texto(720, 472, "OUT−", 11, 700, GND, "middle")
    s.texto(812, 399, "BAT−", 11, 700, GND, "end")
    s.texto(812, 444, "BAT+", 11, 700, BAT, "end")
    s.fio([(660, 150), (660, 300)], TOMADA)
    s.no(660, 150, TOMADA)
    s.fio([(780, 300), (780, 220), (1290, 220), (1290, 150)], SIS)
    s.no(1290, 150, SIS)
    s.texto(800, 212, "saída do elevador: 0,2 V abaixo do V_SIS medido com a tomada (mínimo 4,5 V)", 11, 400,
            COR["suave"])
    s.fio([(660, 480), (660, 600)], GND)
    s.fio([(720, 480), (720, 600)], GND)
    s.no(660, 600, GND)
    s.no(720, 600, GND)

    # ----- bateria: fusível, proteção, célula, divisor -----
    s.fio([(820, 395), (980, 395)], GND)
    s.fio([(820, 440), (880, 440)], BAT)
    _fusivel_h(s, 880, 940, 440, BAT)
    s.texto(910, 425, f"F2 {c['F2']['valor'].split()[1]} A", 11, 400, COR["tinta"], "middle")
    s.fio([(940, 440), (980, 440)], BAT)
    s.caixa(980, 330, 120, 130, "Proteção 1S", "(BMS da célula)")
    s.texto(988, 399, "P−", 11, 700, GND)
    s.texto(988, 444, "P+", 11, 700, BAT)
    s.texto(1092, 399, "B−", 11, 700, GND, "end")
    s.texto(1092, 444, "B+", 11, 700, BAT, "end")
    s.fio([(1100, 395), (1150, 395)], GND)
    s.fio([(1100, 440), (1150, 440)], BAT)
    s.caixa(1150, 330, 150, 130, "Célula 18650", "Li-ion 3,6 V · 3200 mAh")
    s.texto(1158, 399, "−", 14, 700, GND)
    s.texto(1158, 444, "+", 14, 700, BAT)
    s.texto(1232, 425, "2ª célula igual em", 10.5, 400, COR["suave"], "middle")
    s.texto(1232, 438, "paralelo: opcional", 10.5, 400, COR["suave"], "middle")
    s.fio([(860, 440), (860, 455)], BAT)
    s.resistor_v(860, 455, 500, COR["tinta"])
    s.texto(873, 482, f"R3 {c['R3']['valor']}", 11)
    s.fio([(860, 500), (860, 525)], SINAL)
    s.resistor_v(860, 525, 570, COR["tinta"])
    s.texto(873, 552, f"R4 {c['R4']['valor']}", 11)
    s.fio([(860, 570), (860, 600)], GND)
    s.fio([(860, 513), (990, 513)], SINAL)
    _cap_v(s, 960, 513, 600, 560, SINAL)
    s.texto(973, 564, f"C6 {c['C6']['valor'].split()[0]} nF", 11)
    s.etiqueta(990, 513, gp_bat, SINAL)
    s.texto(1054, 517, "bateria ÷ 2", 10.5, 400, COR["suave"])
    for p, cor in (((860, 440), BAT), ((860, 513), SINAL), ((960, 513), SINAL), ((860, 600), GND), ((960, 600), GND)):
        s.no(*p, cor)

    # ----- D1 -----
    s.add(f'<polygon points="1175,138 1175,162 1203,150" fill="{COR["tinta"]}"/>')
    s.add(f'<line x1="1205" y1="136" x2="1205" y2="164" stroke="{COR["tinta"]}" stroke-width="3"/>')
    s.texto(1190, 124, f"D1 {c['D1']['valor'].split()[0]}", 11.5, 700, COR["tinta"], "middle")
    s.texto(1190, 182, "Schottky 3 A", 10.5, 400, COR["suave"], "middle")

    # ----- C3 e C4 em V_SIS -----
    _cap_v(s, 1460, 150, 600, 540, SIS)
    _cap_v(s, 1500, 150, 600, 540, SIS)
    s.texto(1445, 537, f"C3 {c['C3']['valor'].split(' /')[0]}", 11, ancora="end")
    s.texto(1445, 552, f"C4 {c['C4']['valor'].split()[0]} nF", 11, ancora="end")
    s.texto(1445, 567, "junto do pino 5V", 10.5, 400, COR["suave"], "end")
    # D2: zener de grampo (catodo em V_SIS)
    s.fio([(1340, 150), (1340, 368)], SIS)
    s.fio([(1340, 392), (1340, 600)], GND)
    s.add(f'<polygon points="1328,392 1352,392 1340,370" fill="{COR["tinta"]}"/>')
    s.add(f'<polyline points="1324,372 1328,368 1352,368 1356,364" fill="none" stroke="{COR["tinta"]}" stroke-width="2.6"/>')
    s.texto(1360, 378, "D2 zener 5,6 V", 11)
    s.texto(1360, 392, "limita V_SIS", 10.5, 400, COR["suave"])
    for xx in (1340, 1460, 1500):
        s.no(xx, 150, SIS)
        s.no(xx, 600, GND)

    # ----- ESP32 -----
    s.caixa(1580, 210, 160, 360, "ESP32 DevKit V1", "na placa de expansão")
    pinos = ((290, "5V (VIN)", SIS), (340, "3V3", V33), (390, f"{gp_rede} (VN)", SINAL), (440, f"{gp_bat} (VP)", SINAL),
             (490, f"{gp_rele} (D26)", SINAL), (540, "GND", GND))
    for y, nome, cor in pinos:
        s.texto(1588, y + 4, nome, 11.5, 700, cor)
    s.fio([(1580, 540), (1540, 540), (1540, 600)], GND, 3)
    for y, rot, cor in ((340, "3V3", V33), (390, gp_rede, SINAL), (440, gp_bat, SINAL), (490, gp_rele, SINAL)):
        s.fio([(1560, y), (1580, y)], cor)
        _pilula_fim(s, 1560, y, rot, cor)
    s.texto(1660, 596, "Sensores, cartão, display e", 10.5, 400, COR["suave"], "middle")
    s.texto(1660, 610, "botões: esquema-eletrico.svg", 10.5, 400, COR["suave"], "middle")

    # ----- supervisor ESP32-C3 (U3, HW-02) -----
    s.caixa(1180, 628, 360, 72, "U3 · Supervisor ESP32-C3 SuperMini",
            "regulador próprio · sem Wi-Fi · sinais D4, D13 e EN à parte")
    s.fio([(1250, 600), (1250, 628)], GND)
    s.no(1250, 600, GND)
    s.texto(1258, 622, "GND", 10.5, 700, GND)
    s.fio([(1172, 684), (1180, 684)], SIS)
    _pilula_fim(s, 1172, 684, "V_SIS", SIS)
    s.texto(1172, 664, "pela ponte J2", 10.5, 400, COR["suave"], "end")
    # divisor próprio da bateria para o C3 (R7/R8/C7 no GPIO0 do C3; SUP-BAT-01)
    _pilula_centro(s, 1610, 632, "BAT+", BAT)
    s.fio([(1610, 641), (1610, 645)], BAT)
    s.resistor_v(1610, 645, 668, COR["tinta"])
    s.fio([(1610, 668), (1610, 684)], SINAL)
    s.resistor_v(1610, 684, 707, COR["tinta"])
    s.fio([(1610, 707), (1610, 722), (1700, 722)], GND)
    s.fio([(1610, 676), (1700, 676)], SINAL)
    _cap_v(s, 1700, 676, 722, 699, SINAL)
    s.fio([(1540, 676), (1610, 676)], SINAL)
    s.no(1610, 676, SINAL)
    s.no(1700, 722, GND)
    s.etiqueta(1708, 722, "GND", GND)
    s.texto(1620, 661, f"R7 {c['R7']['valor']}", 10.5)
    s.texto(1620, 701, f"R8 {c['R8']['valor']}", 10.5)
    s.texto(1714, 703, f"C7 {c['C7']['valor'].split()[0]} nF", 10.5)
    s.texto(1532, 691, "GPIO0", 10.5, 700, SINAL, "end")

    # ----- lado de 220 V -----
    s.add(f'<rect x="30" y="715" width="670" height="335" rx="10" fill="#fdf3f7" stroke="{AC}" stroke-width="1.6" '
          f'stroke-dasharray="7 5"/>')
    s.texto(170, 738, "LADO DE 220 V CA", 13, 800, AC)
    s.texto(312, 738, "mexer só com o DR desligado; revisão de eletricista antes de ligar", 11.5, 400, AC)
    s.fio([(150, 450), (150, 760), (330, 760), (330, 830)], AC)
    s.fio([(90, 450), (90, 780), (310, 780), (310, 823)], AC)
    s.add(f'<path d="M310,823 A7,7 0 0 0 310,837" fill="none" stroke="{AC}" stroke-width="2.2"/>')
    s.fio([(310, 837), (310, 880)], AC)
    s.caixa(50, 800, 100, 110, "Rede", "220 V CA")
    s.texto(142, 834, "L", 12, 700, AC, "end")
    s.texto(142, 884, "N", 12, 700, AC, "end")
    s.caixa(190, 800, 100, 110, "DR 30 mA", "bipolar")
    s.fio([(150, 830), (190, 830)], AC)
    s.fio([(150, 880), (190, 880)], AC)
    s.fio([(290, 830), (370, 830)], AC)
    _fusivel_h(s, 370, 440, 830, AC)
    s.texto(405, 815, f"F1 {c['F1']['valor'].split(' ', 1)[1]}", 11, 400, COR["tinta"], "middle")
    s.fio([(440, 830), (720, 830)], AC)
    s.texto(580, 822, "fase", 10.5, 400, AC, "middle")
    # neutro: passa pelo canal 2 do relé (corte bipolar; a tomada brasileira não tem polaridade)
    s.fio([(290, 880), (310, 880), (310, 922)], AC)
    s.add(f'<line x1="310" y1="922" x2="326" y2="956" stroke="{AC}" stroke-width="2.2"/>')
    s.add(f'<circle cx="310" cy="962" r="2.6" fill="{AC}"/>')
    s.fio([(310, 962), (310, 1000), (450, 1000)], AC)
    s.texto(334, 936, "COM2→NA2", 10.5, 700, AC)
    s.texto(334, 951, "canal 2 do relé", 10.5, 400, AC)
    s.texto(372, 993, "neutro", 10.5, 400, AC, "middle")
    s.fio([(430, 1000), (430, 935), (450, 935)], AC)
    s.caixa(450, 900, 190, 70, "Válvula 220 V CA", "solenoide, fechada sem energia")
    s.fio([(720, 880), (660, 880), (660, 1000), (640, 1000)], AC)
    s.fio([(660, 935), (640, 935)], AC)
    s.add(f'<rect x="450" y="987" width="190" height="26" rx="6" fill="#ffffff" stroke="{AC}" stroke-width="1.6"/>')
    s.texto(545, 1004, f"RV1 {c['RV1']['valor']}", 11, 400, COR["tinta"], "middle")
    for p in ((330, 830), (310, 880), (430, 1000), (660, 935)):
        s.no(*p, AC)

    # ----- módulo relé -----
    s.add(f'<rect x="720" y="770" width="260" height="140" rx="8" fill="{COR["caixa"]}" stroke="{COR["borda"]}" '
          f'stroke-width="1.6"/>')
    s.texto(868, 850, "Módulo relé (canais 1 e 2)", 14, 700, ancora="middle")
    s.texto(868, 868, "JQC-3FF-S-Z · sem o jumper JD-VCC", 11.5, 400, COR["suave"], "middle")
    s.texto(728, 834, "COM1", 11, 700, AC)
    s.texto(728, 884, "NA1", 11, 700, AC)
    s.texto(868, 898, "IN2 em ponte com IN1 · NF: não usar", 10.5, 400, COR["suave"], "middle")
    for xx, nome, rot, cor in ((770, "JD-VCC", "5V_R", RELE), (830, "GND", "GND_R", GND_R), (890, "VCC", "3V3", V33),
                               (945, "IN1", gp_rele, SINAL)):
        s.fio([(xx, 770), (xx, 721)], cor)
        _pilula_centro(s, xx, 712, rot, cor)
        s.texto(xx, 787, nome, 11, 700, cor, "middle")
    s.fio([(770, 746), (795, 746)], RELE)
    s.fio([(805, 746), (830, 746)], GND_R)
    for xx in (795, 805):
        s.add(f'<line x1="{xx}" y1="736" x2="{xx}" y2="756" stroke="{COR["tinta"]}" stroke-width="2.4"/>')
    s.fio([(890, 746), (902, 746)], V33)
    s.fio([(933, 746), (945, 746)], SINAL)
    s.resistor_h(902, 933, 746, COR["tinta"])
    for p, cor in (((770, 746), RELE), ((830, 746), GND_R), ((890, 746), V33), ((945, 746), SINAL)):
        s.no(*p, cor)
    s.texto(858, 690, f"C1 {c['C1']['valor'].split(' /')[0]} + C2 {c['C2']['valor'].split()[0]} nF entre JD-VCC e GND_R"
            f"  ·  R5 {c['R5']['valor']} entre VCC e IN1", 11, 400, COR["tinta"], "middle")

    # ----- Fonte 2: só a bobina do relé, GND isolado -----
    s.caixa(740, 950, 240, 78, "Fonte 2 · só o relé", "5 V · GND próprio (GND_R)")
    s.texto(860, 1006, "entrada 220 V depois do DR, como a Fonte 1", 10.5, 400, AC, "middle")
    for xx, rot, cor in ((790, "5V_R", RELE), (930, "GND_R", GND_R)):
        s.fio([(xx, 950), (xx, 938)], cor)
        _pilula_centro(s, xx, 929, rot, cor)
    s.texto(860, 1046, "GND_R isolado do GND da estação", 10.5, 700, GND_R, "middle")

    # ----- tabela de componentes -----
    s.add(f'<rect x="1010" y="755" width="730" height="415" rx="10" fill="#ffffff" stroke="{COR["borda"]}" stroke-width="1.2"/>')
    s.texto(1026, 776, "Componentes", 13, 800)
    s.texto(1130, 776, "(● = comprar)", 11, 400, COR["suave"])
    ordem = ("FONTE2", "D1", "D2", "U1", "U2", "U3", "F2", "R1", "R2", "R3", "R4", "R5", "R6", "R7", "R8", "C1", "C2", "C3", "C4", "C5", "C6", "C7")
    y = 793
    for nome in ordem:
        v = c[nome]
        if v.get("comprar"):
            s.add(f'<circle cx="1024" cy="{y - 4}" r="3" fill="{COR["tinta"]}"/>')
        s.texto(1034, y, {"FONTE2": "Fonte 2"}.get(nome, nome), 11, 700)
        s.texto(1082, y, v["valor"], 11)
        s.texto(1248, y, v["funcao"], 11, 400, COR["suave"])
        y += 16.5
    s.add("</svg>")
    return "\n".join(s.p) + "\n"


def verificar() -> int:
    d = carregar()
    erros = []
    inc = raiz_do_firmware()
    if not inc:
        print("ERRO: não achei firmware/.../include/config/board_pins.h")
        return 1
    pinos = dict(re.findall(r"(?m)^\s*#define\s+((?:PIN_|SD_CS_PIN)\w*)\s+(\d+)\b",
                            open(os.path.join(inc, "config", "board_pins.h"), encoding="utf-8").read()))
    em_uso = {int(v): k for k, v in pinos.items()}
    for nome, v in d["gpio"].items():
        if v["firmware"] == "definido":
            if nome not in pinos:
                erros.append(f"{nome} está marcado 'definido', mas não existe em board_pins.h")
            elif int(pinos[nome]) != v["gpio"]:
                erros.append(f"{nome}: energia.json diz GPIO{v['gpio']}, firmware diz GPIO{pinos[nome]}")
        elif v["firmware"] == "reservado":
            if v["gpio"] in em_uso:
                erros.append(f"{nome}: GPIO{v['gpio']} está 'reservado' aqui, mas o firmware já o usa como "
                             f"{em_uso[v['gpio']]} (troque para 'definido' com o nome do #define)")
        else:
            erros.append(f"{nome}: campo 'firmware' deve ser 'definido' ou 'reservado'")
    conhecidos = set(d["trilhos"]) | {f"GPIO{v['gpio']}" for v in d["gpio"].values()}
    usados = set()
    for lig in d["ligacoes"]:
        for ponta in (lig["de"], lig["para"]):
            if ponta in conhecidos:
                continue
            peca = ponta.split(".", 1)[0]
            if peca in d["componentes"]:
                usados.add(peca)
            elif peca not in EXTERNOS:
                erros.append(f"ligação {lig['de']} → {lig['para']}: '{ponta}' não é trilho, GPIO nem componente")
    for nome in sorted(set(d["componentes"]) - usados):
        erros.append(f"componente {nome} não aparece em nenhuma ligação")
    try:
        atual = open(SVG, encoding="utf-8").read()
    except OSError:
        atual = ""
    if atual != gerar_svg(d):
        erros.append("energia-reserva.svg não é o que o gerador produz: rode 'python3 energia.py gerar' e commite")
    for e in erros:
        print("ERRO " + e)
    print(f"energia e reserva: {len(d['gpio'])} GPIOs, {len(d['componentes'])} componentes e {len(d['ligacoes'])} ligações "
          f"conferidos | com erro: {len(erros)}")
    return 1 if erros else 0


def main(argv):
    if len(argv) == 2 and argv[1] == "gerar":
        with open(SVG, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(gerar_svg(carregar()))
        print("gravado: " + os.path.relpath(SVG))
        return 0
    if len(argv) == 2 and argv[1] == "verificar":
        return verificar()
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
