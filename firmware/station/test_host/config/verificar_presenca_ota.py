#!/usr/bin/env python3
"""
AgroSmart V5 - verificador da presenca antes do disconnect do OTA (v5.34.1, FW-OTA-PRES-01).

No MQTT, `client.disconnect()` manda o pacote DISCONNECT ("saida educada") e o broker DESCARTA o
LWT. No TB-46 de 16/12 o OTA saia assim do MQTT antes do download e a presenca retida ficava
"online" por ~17 min com a estacao sem internet (um LIGAR foi aceito as 04:37:47Z).

Regra conferida aqui: em ota_manager.cpp todo `client.disconnect()` precisa ter, nas 25 linhas
antes, uma presenca "offline" publicada (`publishPresenceOffline(` ou `publishPresenceOtaRebooting(`).
E o do download precisa usar o motivo "ota_download".

Uso: python verificar_presenca_ota.py [pasta do firmware]   (codigo 0 = ok, 1 = falha, 2 = erro)
Sem dependencias (roda no PC do titular, no sandbox e no CI).
"""
import os
import re
import sys

JANELA = 25
PRESENCA = re.compile(r'publishPresence(Offline|OtaRebooting)\s*\(')


def sem_comentario(linha):
    return linha.split('//', 1)[0]


def main():
    root = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
    p = os.path.join(root, 'src', 'services', 'ota_manager.cpp')
    try:
        linhas = open(p, encoding='utf-8').read().splitlines()
    except OSError as e:
        print('erro: %s' % e)
        return 2

    falhas = []
    achados = 0
    download_ok = False
    for i, l in enumerate(linhas):
        if 'client.disconnect()' not in sem_comentario(l):
            continue
        achados += 1
        antes = [sem_comentario(x) for x in linhas[max(0, i - JANELA):i]]
        if not any(PRESENCA.search(x) for x in antes):
            falhas.append('linha %d: client.disconnect() sem presenca offline nas %d linhas antes' % (i + 1, JANELA))
        if any('publishPresenceOffline("ota_download")' in x for x in antes):
            download_ok = True

    if achados == 0:
        falhas.append('nenhum client.disconnect() em ota_manager.cpp (o arquivo mudou? revise este verificador)')
    if not download_ok:
        falhas.append('falta publishPresenceOffline("ota_download") antes do disconnect que libera a RAM do download')

    if falhas:
        print('presenca do OTA: FALHA')
        for f in falhas:
            print('  - ' + f)
        return 1
    print('presenca do OTA OK: %d disconnect(s) com presenca offline antes (FW-OTA-PRES-01)' % achados)
    return 0


if __name__ == '__main__':
    sys.exit(main())
