/**
 * Testes da 5.66.1 (reversão do pacote 5 / WEB-06, decisão do titular de 08/12): o Usuário Teste
 * vê TODOS os logs de auditoria (somente leitura). Nada no site lê `history_guest`.
 */
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { describe, expect, it } from 'vitest';

const raiz = resolve(__dirname, '..');
const src = (p: string) => readFileSync(resolve(raiz, p), 'utf8').replace(/\r\n/g, '\n');

function fontes(dir: string): string[] {
  const out: string[] = [];
  for (const nome of readdirSync(dir)) {
    const p = join(dir, nome);
    if (statSync(p).isDirectory()) { if (nome !== 'test') out.push(...fontes(p)); }
    else if (/\.(ts|tsx)$/.test(nome)) out.push(p);
  }
  return out;
}

describe('WEB-5661 convidado vê todos os logs (somente leitura)', () => {
  it('WEB-5661-01 nenhum código do site cita history_guest', () => {
    const achados = fontes(raiz).filter((p) => readFileSync(p, 'utf8').includes('history_guest'));
    expect(achados).toEqual([]);
  });

  it('WEB-5661-02 a linha do tempo lê a coleção history para qualquer perfil', () => {
    const repo = src('features/events/api/eventRepository.ts');
    expect(repo).toContain("collection(firestoreDb, 'devices', params.deviceId, 'history')");
    expect(src('pages/LogsPage.tsx')).toContain('<EventsTimeline device={selectedDevice} canManage={!isDemoUser} />');
  });

  it('WEB-5661-03 convidado continua sem excluir (só o titular gerencia)', () => {
    expect(src('pages/LogsPage.tsx')).toContain('canManage={!isDemoUser}');
  });
});
