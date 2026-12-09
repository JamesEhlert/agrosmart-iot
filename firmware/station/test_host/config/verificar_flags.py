#!/usr/bin/env python3
"""
AgroSmart V5 - verificador de flags de build (v5.30.2, T-16).

Em 07/12 a fw 5.30.1 saiu com sys.schema = 2: o app_config.h dizia 3 num
`#ifndef TELEMETRY_SCHEMA_VERSION`, mas o platformio.ini tinha `-D TELEMETRY_SCHEMA_VERSION=2`,
e o -D sempre vence. Este verificador compara TODO `-D NOME=valor` do platformio.ini com o
padrao `#ifndef NOME / #define NOME valor` do app_config.h e reprova se forem diferentes.

Uso: python verificar_flags.py [pasta do firmware]   (codigo 0 = ok, 1 = divergencia, 2 = erro)
Sem dependencias (roda no PC do titular e no sandbox).
"""
import os
import re
import sys


def norm(v):
    v = v.strip().replace('\\"', '"').strip('"')
    v = re.sub(r'(?<=\d)(UL|ULL|U|L)$', '', v)
    return v


def main():
    root = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
    ini_p = os.path.join(root, 'platformio.ini')
    cfg_p = os.path.join(root, 'include', 'config', 'app_config.h')
    try:
        ini = open(ini_p, encoding='utf-8').read()
        cfg = open(cfg_p, encoding='utf-8').read()
    except OSError as e:
        print('ERRO: nao consegui ler %s' % e)
        return 2
    flags = re.findall(r'^\s*-D\s*([A-Z][A-Z0-9_]*)=(\S+)', ini, re.M)
    fallbacks = dict(re.findall(r'#ifndef\s+([A-Z][A-Z0-9_]*)\s*\n\s*#define\s+\1\s+([^\s/]+)', cfg))
    if not flags:
        print('ERRO: nenhuma flag -D encontrada no platformio.ini')
        return 2
    bad = 0
    checked = 0
    for name, val in flags:
        if name not in fallbacks:
            continue
        checked += 1
        a, b = norm(val), norm(fallbacks[name])
        if a != b:
            bad += 1
            print('DIVERGE %s: platformio.ini=%s | app_config.h=%s (o -D vence)' % (name, a, b))
    if bad:
        return 1
    print('flags OK: %d conferida(s) (%s)' % (checked, ', '.join(n for n, _ in flags if n in fallbacks)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
