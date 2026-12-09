#!/usr/bin/env python3
"""
AgroSmart V5 - v5.30.4: confere as copias locais de prototipo. Um .cpp de firmware/src que
DECLARA por conta propria uma funcao que ja esta num header de firmware/include precisa ter
EXATAMENTE os mesmos tipos de parametros do header.

Por que: em 08/12 00:41Z o primeiro build da 5.30.4 quebrou no linker ("undefined reference to
enqueueAck(...7 parametros)"): o header ganhou um parametro e o task_valve_control.cpp tinha uma
copia antiga do prototipo. Em C++ isso e outra sobrecarga: compila e so o linker reclama, depois
de ~1 min de build. Este verificador acusa em menos de 1 s, antes de compilar.
Copia identica e aceita (as de sd_telemetry_wal.cpp e nvs_store.cpp existem para os testes no PC
nao puxarem o MQTT/OTA inteiro); copia divergente reprova.

Uso: python -B verificar_declaracoes.py <pasta firmware>   (codigo 0 = ok, 1 = divergente)
"""
import os, re, sys

# Prototipo no nivel do arquivo: comeca na coluna 0, termina em ");" sem corpo "{".
PROTO = re.compile(r'^(?!static\b|extern\b|return\b|typedef\b|using\b|#)[A-Za-z_][\w:<>\*&\s,]*?\b([A-Za-z_]\w*)\s*\(([^;{}()]*(?:\([^;{}()]*\)[^;{}()]*)*)\)\s*(?:const\s*)?;', re.M)

def strip_comments(t):
    t = re.sub(r'/\*.*?\*/', lambda m: '\n' * m.group(0).count('\n'), t, flags=re.S)
    return re.sub(r'//[^\n]*', '', t)

TIPOS = {'const', 'unsigned', 'signed', 'char', 'int', 'long', 'short', 'bool', 'float', 'double',
         'void', 'struct', 'volatile'}

def assinatura(params):
    """Tipos dos parametros, sem nomes nem valores padrao: 'const char*,int32_t'."""
    params = re.sub(r'\s+', ' ', params).strip()
    if params in ('', 'void'):
        return ''
    out = []
    for p in params.split(','):
        p = p.split('=')[0].strip()
        p = re.sub(r'\s*([*&])\s*', r'\1 ', p).strip()
        toks = p.split()
        if len(toks) >= 2 and re.fullmatch(r'[A-Za-z_]\w*', toks[-1]) and toks[-1] not in TIPOS:
            toks = toks[:-1]
        out.append(re.sub(r'\s+([*&])', r'\1', ' '.join(toks)))
    return ', '.join(out)

def protos(path):
    t = strip_comments(open(path, 'rb').read().decode('utf-8', 'replace').replace('\r\n', '\n'))
    out = []
    for m in PROTO.finditer(t):
        nome = m.group(1)
        if nome in ('if', 'while', 'for', 'switch', 'sizeof', 'return'):
            continue
        linha = t.count('\n', 0, m.start()) + 1
        out.append((nome, linha, assinatura(m.group(2))))
    return out

def main():
    if len(sys.argv) != 2:
        print('uso: python verificar_declaracoes.py <pasta firmware>'); return 2
    fw = sys.argv[1]
    no_header = {}
    for d, _, fs in os.walk(os.path.join(fw, 'include')):
        for f in fs:
            if f.endswith('.h') and f != 'secrets.h':
                rel = os.path.relpath(os.path.join(d, f), fw).replace(os.sep, '/')
                for nome, _, sig in protos(os.path.join(d, f)):
                    no_header.setdefault(nome, []).append((rel, sig))
    achados, iguais = [], []
    n = 0
    for d, _, fs in os.walk(os.path.join(fw, 'src')):
        for f in fs:
            if not f.endswith('.cpp'):
                continue
            p = os.path.join(d, f)
            n += 1
            rel = os.path.relpath(p, fw).replace(os.sep, '/')
            for nome, linha, sig in protos(p):
                if nome not in no_header:
                    continue
                if any(sig == hs for _, hs in no_header[nome]):
                    iguais.append('%s:%d %s(%s)' % (rel, linha, nome, sig))
                else:
                    achados.append('%s:%d declara %s(%s), mas %s tem %s -> use o #include do header' % (
                        rel, linha, nome, sig, no_header[nome][0][0],
                        ' / '.join('(%s)' % hs for _, hs in no_header[nome])))
    if achados:
        print('PROTOTIPOS DIVERGENTES: %d (o linker reprovaria com "undefined reference")' % len(achados))
        for a in achados:
            print('  - ' + a)
        return 1
    print('declaracoes OK: %d .cpp conferidos, %d copia(s) local(is) identica(s) ao header%s' % (
        n, len(iguais), (': ' + '; '.join(iguais)) if iguais else ''))
    return 0

if __name__ == '__main__':
    sys.exit(main())
