#!/usr/bin/env python3
"""
AgroSmart V5 - conferidor dos buffers e documentos JSON sem trava (v5.35.2, FW-STATIC-BUF-01).

Estas funcoes usam documento JSON ou buffer ESTATICO (um so para o programa inteiro) e nao tem trava:
  buildTelemetryJson, buildPresenceJson, publishCommandAckDirect, publishDurableRecord e o buffer
  g_netSharedJsonBuf. Hoje isso e seguro porque so a tarefa de rede (taskNetworkStorage e o que ela
  chama, inclusive o OTA) usa cada uma. Uma chamada nova a partir de OUTRA tarefa (sensores, valvula,
  display) escreveria no mesmo buffer ao mesmo tempo e mandaria JSON estragado para a nuvem ou para o cartao.

O compilador nao ve isso. Este conferidor conta, arquivo por arquivo, quantas vezes cada nome aparece
(fora de comentario de linha) e compara com a tabela abaixo, conferida a mao em 17/12 e 19/12/2026.
Qualquer uso novo, removido ou em arquivo novo faz o conferidor falhar. Ai o caminho e:
  1. confirmar que a chamada nova roda na tarefa de rede (ou dar a ela um buffer proprio / uma trava);
  2. atualizar a tabela USOS neste arquivo, no mesmo PR, dizendo no PR por que e seguro.

Uso: python verificar_buffers_rede.py [pasta do firmware]   (codigo 0 = ok, 1 = falha, 2 = erro)
Sem dependencias (roda no PC do titular, no sandbox e no CI).
"""
import os
import re
import sys

# nome -> {arquivo (relativo a pasta do firmware, com "/"): quantas vezes aparece}
USOS = {
    'buildTelemetryJson': {
        'include/services/diagnostics_service.h': 1,   # declaracao
        'src/services/diagnostics_service.cpp': 2,     # definicao + texto do log de estouro
        'src/hal/sd_telemetry_wal.cpp': 1,             # dreno da fila de RAM (tarefa de rede)
        'src/tasks/task_network_storage.cpp': 1,       # laco da tarefa de rede
    },
    'buildPresenceJson': {
        'include/services/diagnostics_service.h': 1,   # declaracao
        'src/services/diagnostics_service.cpp': 1,     # definicao
        'src/services/mqtt_link.cpp': 2,               # presenca online e offline (tarefa de rede)
        'src/services/ota_manager.cpp': 1,             # LWT na reconexao do fim do OTA (o OTA roda na tarefa de rede)
        'src/tasks/task_network_storage.cpp': 1,       # LWT na conexao MQTT
    },
    'publishCommandAckDirect': {
        'include/services/mqtt_link.h': 1,             # declaracao
        'src/services/mqtt_link.cpp': 3,               # definicao + 2 chamadas (dreno dos ACKs, tarefa de rede)
    },
    'publishDurableRecord': {
        'src/services/mqtt_link.cpp': 3,               # definicao (static) + 2 chamadas
    },
    'g_netSharedJsonBuf': {
        'include/hal/sd_telemetry_wal.h': 1,           # declaracao
        'src/hal/sd_telemetry_wal.cpp': 15,            # definicao + pendingFlushTick e gracefulDrainBeforeOtaReboot
        'src/tasks/task_network_storage.cpp': 4,       # montar, gravar e publicar a leitura
    },
}
PASTAS = ('src', 'include')
EXTENSOES = ('.cpp', '.h', '.hpp', '.ino')


def sem_comentario(linha):
    return linha.split('//', 1)[0]


def contar(root):
    achado = {nome: {} for nome in USOS}
    padroes = {nome: re.compile(r'\b' + re.escape(nome) + r'\b') for nome in USOS}
    for pasta in PASTAS:
        base = os.path.join(root, pasta)
        for dirpath, _dirs, files in os.walk(base):
            for f in sorted(files):
                if not f.endswith(EXTENSOES):
                    continue
                caminho = os.path.join(dirpath, f)
                rel = os.path.relpath(caminho, root).split(os.sep)
                rel = '/'.join(rel)
                with open(caminho, encoding='utf-8', errors='replace') as fh:
                    for linha in fh:
                        codigo = sem_comentario(linha)
                        for nome, pad in padroes.items():
                            n = len(pad.findall(codigo))
                            if n:
                                achado[nome][rel] = achado[nome].get(rel, 0) + n
    return achado


def comparar(achado):
    falhas = []
    for nome, esperado in USOS.items():
        real = achado.get(nome, {})
        for arq in sorted(set(esperado) | set(real)):
            e, r = esperado.get(arq, 0), real.get(arq, 0)
            if e == r:
                continue
            if e == 0:
                falhas.append('%s: uso NOVO em %s (%d). Confirme que roda na tarefa de rede e atualize a tabela USOS'
                              % (nome, arq, r))
            elif r == 0:
                falhas.append('%s: nao aparece mais em %s (a tabela USOS espera %d): atualize a tabela' % (nome, arq, e))
            else:
                falhas.append('%s: %d uso(s) em %s, a tabela USOS espera %d. Confira o uso novo (tarefa de rede?) '
                              'e atualize a tabela' % (nome, r, arq, e))
    return falhas


def main():
    root = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
    if not os.path.isdir(os.path.join(root, 'src')):
        print('erro: pasta do firmware sem src/: %s' % root)
        return 2
    try:
        achado = contar(root)
    except OSError as e:
        print('erro: %s' % e)
        return 2
    falhas = comparar(achado)
    if falhas:
        print('buffers da rede: FALHA')
        for f in falhas:
            print('  - ' + f)
        return 1
    total = sum(sum(v.values()) for v in USOS.values())
    print('buffers da rede OK: %d nomes, %d usos conferidos (FW-STATIC-BUF-01)' % (len(USOS), total))
    return 0


if __name__ == '__main__':
    sys.exit(main())
