/**
 * Testes da 5.75.0: erros claros e pendências do backlog do site (11/12/2026).
 * - SEC-UI-02: nenhuma tela mostra a mensagem crua do erro (Firestore em inglês, navegador, internos).
 * - WEB-57: convidado clica numa agenda do titular e recebe um aviso visível (antes "não fazia nada").
 * - WEB-58: no celular, filtros dos gráficos e o nome do tempo quebram a linha em vez de cortar.
 * - UX-13: jargão fora das telas de uso (agendas e leituras).
 * - WEB-62: e-mails de exemplo só com example.com.
 */
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join, relative, resolve, sep } from 'node:path';
import { describe, expect, it } from 'vitest';
import { ApiException, UnauthorizedException } from '../shared/api/httpClient';
import { NETWORK_ERROR_MESSAGE, userFacingError } from '../shared/lib/userFacingError';

const SRC = resolve(__dirname, '..');
const src = (p: string) => readFileSync(resolve(SRC, p), 'utf8').replace(/\r\n/g, '\n');
function walk(dir: string, out: string[] = []): string[] {
  for (const name of readdirSync(dir)) {
    const p = join(dir, name);
    if (statSync(p).isDirectory()) { if (name !== 'test') walk(p, out); }
    else if (/\.tsx?$/.test(name)) out.push(p);
  }
  return out;
}

describe('WEB-575 SEC-UI-02: mensagens de erro para pessoas', () => {
  it('WEB-575-01 Firestore: frase em português pelo código, nunca o texto original', () => {
    const fe = Object.assign(new Error('Missing or insufficient permissions.'), { code: 'permission-denied' });
    expect(userFacingError(fe, 'X')).toBe('Você não tem permissão para fazer isso.');
    const un = Object.assign(new Error('Failed to get document because the client is offline.'), { code: 'firestore/unavailable' });
    expect(userFacingError(un, 'X')).toContain('Sem conexão com o banco de dados');
  });

  it('WEB-575-02 rede, cancelamento e erro técnico desconhecido', () => {
    expect(userFacingError(new TypeError('Failed to fetch'), 'X')).toBe(NETWORK_ERROR_MESSAGE);
    expect(userFacingError(new DOMException('x', 'AbortError'), 'X')).toBe('A operação foi cancelada.');
    expect(userFacingError(new Error('Cannot read properties of undefined (reading "id")'), 'Padrão')).toBe('Padrão');
    expect(userFacingError(new Error('FirebaseError: internal'), 'Padrão')).toBe('Padrão');
    expect(userFacingError('texto solto', 'Padrão')).toBe('Padrão');
  });

  it('WEB-575-03 API: mensagem do servidor (já escrita para a pessoa), menos a interna; 401 = sessão', () => {
    expect(userFacingError(new ApiException(429, 'Aguarde 15 s entre acionamentos.'), 'X')).toBe('Aguarde 15 s entre acionamentos.');
    expect(userFacingError(new ApiException(500, 'Erro interno na Lambda'), 'Padrão')).toBe('Padrão');
    expect(userFacingError(new UnauthorizedException('Token inválido ou expirado'), 'X')).toBe('Sua sessão expirou. Entre de novo.');
  });

  it('WEB-575-04 validação do próprio site em português passa', () => {
    expect(userFacingError(new Error('Escolha pelo menos um dia da semana.'), 'X')).toBe('Escolha pelo menos um dia da semana.');
  });

  it('WEB-575-05 guarda: nenhum componente põe err.message cru na tela', () => {
    const offenders: string[] = [];
    for (const f of walk(SRC)) {
      if (!f.endsWith('.tsx')) continue;
      const code = readFileSync(f, 'utf8');
      code.split('\n').forEach((line, i) => {
        if (/(\(\w+ as Error\)\?\.message|\berr\.message)\s*\|\|/.test(line) && !line.includes('TIMEOUT_ACK')) {
          offenders.push(`${relative(SRC, f).split(sep).join('/')}:${i + 1}`);
        }
      });
    }
    expect(offenders).toEqual([]);
  });

  it('WEB-575-06 carregar a estação: sem o id da estação nem o texto do Firestore', () => {
    const p = src('app/providers/AppProviders.tsx');
    expect(p).toContain("userFacingError(err, 'Não foi possível carregar os dados da estação agora.')");
    expect(p).not.toContain('Não foi possível carregar os dados da estação ${selectedDeviceId}');
  });
});

describe('WEB-575 WEB-57: agenda protegida do convidado', () => {
  it('WEB-575-07 clique numa agenda protegida abre um aviso flutuante com o motivo', () => {
    const l = src('features/schedules/components/ScheduleList.tsx');
    expect(l).toContain("warnProtected(sched, 'edit')");
    expect(l).toContain("warnProtected(sched, 'delete')");
    expect(l).toContain("warnProtected(sched, 'toggle')");
    expect(l).toContain("'Agenda do administrador'");
    expect(l).toContain('aria-disabled={isProtected || undefined}');
  });
});

describe('WEB-575 WEB-58 / UX-13 / WEB-62', () => {
  it('WEB-575-08 celular: filtros do gráfico e nome do tempo quebram a linha', () => {
    expect(src('features/telemetry/components/TelemetryChartCard.tsx')).not.toContain('flex-nowrap');
    const banner = src('features/weather/components/WeatherSummaryBanner.tsx');
    expect(banner).toContain('max-w-full break-words');
  });

  it('WEB-575-09 jargão fora das telas de uso (o cabeçalho de comentário pode citar)', () => {
    const code = (p: string) => src(p).replace(/\/\*[\s\S]*?\*\//g, '');
    expect(code('features/schedules/components/ScheduleFormModal.tsx')).not.toContain('FreeRTOS');
    expect(code('features/telemetry/components/TelemetryReadingsTable.tsx')).not.toMatch(/DynamoDB|HMAC/);
    expect(code('features/station-settings/components/NvsCalibrationCard.tsx')).not.toContain('broker MQTT');
  });

  it('WEB-575-10 e-mails de exemplo só com example.com nos testes do site', () => {
    const t = src('test/agrosmart_unit.test.ts');
    expect(t).not.toMatch(/@agrosmart\.com/);
    expect(t).toContain('demo@example.com');
  });
});
